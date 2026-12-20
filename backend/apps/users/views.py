"""
Auth views for HireHub.

Endpoints:
    POST /api/v1/auth/signup/        → Create Supabase user + Django profile
    POST /api/v1/auth/verify-email/  → Verify email with 6-digit OTP
    POST /api/v1/auth/login/         → Authenticate via Supabase, return tokens
    GET  /api/v1/auth/me/            → Get the current user's profile
"""

from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework import status
from django.core.cache import cache
from django.conf import settings
from supabase import create_client

from .models import User
from .serializers import (
    UserSerializer,
    SignupSerializer,
    VerifySerializer,
)
from .tasks import send_verification_email

import logging
import time

from .permissions import IsFullyVerified, IsEmailVerified

logger = logging.getLogger(__name__)

# ── Supabase admin client (uses service role key) ──
supabase = create_client(settings.SUPABASE_URL, settings.SUPABASE_SERVICE_ROLE_KEY)


def _is_transient_network_error(exc):
    """Return True if an exception looks like a transient DNS or connection failure."""
    msg = str(exc).lower()
    return any(
        needle in msg
        for needle in ('getaddrinfo failed', '11001', 'connecterror', 'timed out', 'connection reset')
    )


def _call_with_retry(fn, retries=2, delay=0.5):
    """Retry a callable briefly on transient DNS/network errors."""
    last_exc = None
    for attempt in range(retries + 1):
        try:
            return fn()
        except Exception as exc:
            last_exc = exc
            if attempt < retries and _is_transient_network_error(exc):
                time.sleep(delay * (attempt + 1))
                continue
            raise last_exc


# ──────────────────────────────────────────────
#  POST /api/v1/auth/signup/
# ──────────────────────────────────────────────
@api_view(['POST'])
@permission_classes([AllowAny])
def signup(request):
    """
    Register a new user.

    1. Validate input
    2. Create the user in Supabase Auth
    3. Create a matching Django profile
    4. Fire off an email verification OTP
    """
    serializer = SignupSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    
    email = data['email'].strip().lower()
    phone = data.get('phone_number')
    if phone:
        phone = phone.strip()
    if not phone:
        phone = None

    # Check for existing records first to give clean, readable error messages
    if User.objects.filter(email=email).exists():
        return Response(
            {'error': 'An account with this email already exists. Please log in.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if phone and User.objects.filter(phone_number=phone).exists():
        return Response(
            {'error': 'An account with this phone number already exists.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    sb_user = None
    user = None

    try:
        # Create user in Supabase Auth
        sb_response = _call_with_retry(lambda: supabase.auth.admin.create_user({
            'email': email,
            'password': data['password'],
            'email_confirm': True,  # Auto-confirm in Supabase; we handle actual verification via OTP
        }))

        sb_user = sb_response.user

        user = User.objects.create(
            id=sb_user.id,
            email=email,
            full_name=data['full_name'],
            phone_number=phone,
        )

        sign_in = _call_with_retry(lambda: supabase.auth.sign_in_with_password({
            'email': email,
            'password': data['password']
        }))

        # Send verification OTP (non-blocking / error-tolerant)
        try:
            send_verification_email.delay(str(user.id), user.email)
        except Exception as mail_err:
            logger.error(f"Failed to send verification email for {email}: {mail_err}")

        return Response({
            'message': 'Account created. Check your email for a verification code.',
            'user_id': str(user.id),
            'access_token': sign_in.session.access_token,
            'refresh_token': sign_in.session.refresh_token,
            'user': UserSerializer(user).data,
            'next_step': 'verify'
        }, status=status.HTTP_201_CREATED)

    except Exception as e:
        logger.error(f"Signup failed for {email}: {e}")

        # Cleanup if partial creation happened
        if user:
            try:
                user.delete()
            except Exception:
                pass
        if sb_user:
            try:
                supabase.auth.admin.delete_user(sb_user.id)
            except Exception:
                pass

        error_msg = str(e)
        if 'already registered' in error_msg.lower() or 'already exists' in error_msg.lower():
            return Response(
                {'error': 'An account with this email already exists. Please log in.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if _is_transient_network_error(e):
            return Response(
                {
                    'error': 'Unable to reach Supabase authentication servers (DNS/network error). Please check your internet connection or try switching DNS to 1.1.1.1 / 8.8.8.8.',
                    'detail': error_msg,
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        return Response(
            {'error': 'Signup failed. Please try again.', 'detail': error_msg},
            status=status.HTTP_400_BAD_REQUEST,
        )

@api_view(['POST'])
@permission_classes([AllowAny])
def oauth_callback(request):
    """
    Called after Supabase OAuth completes.
    Frontend sends the access_token it got from Supabase.
    We create/update the user record in Django.
    """
    access_token=request.data.get('access_token')

    if not access_token:
        return Response(
            {'error':
            'Access token is required'},
            status=status.HTTP_400_BAD_REQUEST
        )
    
    try:
        # Validate the token with Supabase
        sb_response = supabase.auth.get_user(access_token)
        sb_user = sb_response.user

        if not sb_user:
            return Response(
                {'error': 'Invalid access token'},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        # Get or create the Django user
        phone = sb_user.user_metadata.get('phone_number', '') or None
        user, created = User.objects.get_or_create(
            id=sb_user.id,
            defaults={
                'email': sb_user.email,
                'full_name': sb_user.user_metadata.get('full_name', ''),
                'role': sb_user.user_metadata.get('role', 'client'),
                'phone_number': phone,
                'is_email_verified': True,   # Google already verified email
                'auth_provider': 'google',
            }
        )

        if created:
            return Response({
                'message': 'Account via OAuth created successfully',
                'user_id': str(user.id),
                'is_new': True,
                'next_step': 'home',
                'access_token': access_token,
                'user': UserSerializer(user).data,
            }, status=status.HTTP_201_CREATED)

        else:
            return Response({
                'message':      'Login successful.',
                'is_new':       False,
                'next_step':    'home',
                'access_token': access_token,
                'user':         UserSerializer(user).data,
            })
    except Exception as e:
        logger.error(f"OAuth callback failed: {e}")
        return Response(
            {'error': 'Failed to process OAuth callback. Please try again.'},
            status=status.HTTP_400_BAD_REQUEST,
        )


def _resolve_verification_user(request):
    """Return the authenticated user or look up the user by email from request data."""
    if request.user and request.user.is_authenticated:
        return request.user
    email = request.data.get('email')
    if email:
        return User.objects.filter(email=email.strip().lower()).first()
    return None


def _verify_email_otp(user, email_otp):
    """Validate and consume the cached email OTP, returning an error dict if invalid."""
    if user.is_email_verified:
        return {}

    cached = cache.get(f"otp:email:{user.id}")
    if cached is None:
        return {'email_otp': 'OTP has expired. Please request a new one.'}
    if email_otp != cached:
        return {'email_otp': 'Invalid email OTP.'}

    user.is_email_verified = True
    user.save(update_fields=['is_email_verified', 'updated_at'])
    cache.delete(f"otp:email:{user.id}")
    return {}


# ──────────────────────────────────────────────
#  POST /api/v1/auth/verify-email/
# ──────────────────────────────────────────────

@api_view(['POST'])
@permission_classes([AllowAny])
def verify(request):
    """Single endpoint to verify email via OTP."""
    user = _resolve_verification_user(request)
    if not user:
        return Response(
            {'error': 'Authentication required. Please log in or provide your email.'},
            status=status.HTTP_401_UNAUTHORIZED
        )

    email_otp = request.data.get('email_otp')
    if not email_otp:
        return Response(
            {'error': 'Please provide the email OTP.'},
            status=status.HTTP_400_BAD_REQUEST
        )

    errors = _verify_email_otp(user, email_otp)
    if errors:
        return Response(errors, status=status.HTTP_400_BAD_REQUEST)

    return Response({'message': 'Email verified successfully.'})
        


    
# ──────────────────────────────────────────────
#  POST /api/v1/auth/login/
# ──────────────────────────────────────────────
@api_view(['POST'])
@permission_classes([AllowAny])
def login(request):
    """
    Authenticate via Supabase and return access + refresh tokens.
    The frontend stores these tokens and sends the access token
    as `Authorization: Bearer <token>` on subsequent requests.
    """
    email = request.data.get('email')
    password = request.data.get('password')

    if not email or not password:
        return Response(
            {'error': 'Email and password are required.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        # Authenticate against Supabase Auth
        sb_response = supabase.auth.sign_in_with_password({
            'email': email,
            'password': password,
        })

        # Also fetch the user's profile from our database
        user = User.objects.get(id=sb_response.user.id)

        return Response({
            'access_token': sb_response.session.access_token,
            'refresh_token': sb_response.session.refresh_token,
            'expires_in': sb_response.session.expires_in,
            'user': UserSerializer(user).data,
        })

    except User.DoesNotExist:
        return Response(
            {'error': 'User profile not found. Please sign up first.'},
            status=status.HTTP_404_NOT_FOUND,
        )
    except Exception as e:
        logger.error(f"Login failed for {email}: {e}")
        return Response(
            {'error': 'Invalid email or password.'},
            status=status.HTTP_401_UNAUTHORIZED,
        )




# ──────────────────────────────────────────────
#  GET /api/v1/auth/me/
# ──────────────────────────────────────────────
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def me(request):
    """Return the authenticated user's profile."""
    return Response(UserSerializer(request.user).data)


# ──────────────────────────────────────────────
#  POST /api/v1/auth/verify-account/
#  Verify email OTP
# ──────────────────────────────────────────────
@api_view(['POST'])
@permission_classes([AllowAny])
def verify_account(request):
    """
    Verify email via OTP. Accepts an authenticated user or an email fallback.

    Expects:
        {
            "email_otp": "123456",
            "email": "user@example.com"  // optional if authenticated
        }
    """
    user = _resolve_verification_user(request)
    if not user:
        return Response(
            {'error': 'Authentication required. Please log in or provide your email.'},
            status=status.HTTP_401_UNAUTHORIZED,
        )

    email_otp = request.data.get('email_otp')
    if not email_otp:
        return Response(
            {'error': 'Provide email_otp.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    errors = _verify_email_otp(user, email_otp)
    if errors:
        return Response({'errors': errors}, status=status.HTTP_400_BAD_REQUEST)

    return Response({
        'message': 'Verification successful.',
        'is_email_verified': user.is_email_verified,
    })


# ──────────────────────────────────────────────
#  POST /api/v1/auth/resend-otp/
# ──────────────────────────────────────────────
@api_view(['POST'])
@permission_classes([AllowAny])
def resend_otp(request):
    """
    Resend OTP for email. Accepts an authenticated user or an email fallback.

    Expects:
        { "type": "email", "email": "user@example.com" }
    """
    user = _resolve_verification_user(request)
    if not user:
        return Response(
            {'error': 'Authentication required. Please log in or provide your email.'},
            status=status.HTTP_401_UNAUTHORIZED,
        )

    if not user.is_email_verified:
        try:
            send_verification_email.delay(str(user.id), user.email)
        except Exception as mail_err:
            logger.error(f"Failed to resend verification email for {user.email}: {mail_err}")
            return Response(
                {'error': 'Failed to send verification email. Please try again.'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    return Response({'message': 'OTP resent to your email.'})


@api_view(['POST'])
@permission_classes([IsFullyVerified])
def logout(request):
    try:
        auth_header = request.headers.get('Authorization', '')
        token = auth_header.split(' ')[1]
        supabase.auth.admin.sign_out(token)
    except Exception:
        pass  # even if Supabase fails, we treat as logged out

    return Response({'message': 'Logged out successfully.'})




# ──────────────────────────────────────────────
#  GET/PATCH /api/v1/auth/profile/
# ──────────────────────────────────────────────
from .serializers import ProfileUpdateSerializer, ChangePasswordSerializer

@api_view(['GET', 'PATCH'])
@permission_classes([IsFullyVerified])
def profile(request):
    """
    GET  → return current user's full profile
    PATCH → update editable fields (name, locality, avatar, phone, lat/lng)

    Why one endpoint for both?
    The frontend profile page loads data (GET) then submits changes (PATCH).
    Keeping them on the same URL makes the API intuitive — the URL
    represents the resource, the HTTP method represents the action.
    """
    if request.method == 'GET':
        return Response(UserSerializer(request.user).data)

    # PATCH
    serializer = ProfileUpdateSerializer(
        request.user,
        data=request.data,
        partial=True   # partial=True means fields are optional — only update what's sent
    )
    serializer.is_valid(raise_exception=True)
    serializer.save()

    # Return full profile after update so frontend stays in sync
    return Response(UserSerializer(request.user).data)


# ──────────────────────────────────────────────
#  POST /api/v1/auth/change-password/
# ──────────────────────────────────────────────
@api_view(['POST'])
@permission_classes([IsFullyVerified])
def change_password(request):
    """
    Change password via Supabase Admin API.

    Why Supabase Admin API and not the user-facing API?
    The user-facing password update requires the current password.
    Using the admin API lets us handle this server-side cleanly
    without asking the user to re-enter their current password.

    Security note: This endpoint is already protected by IsFullyVerified
    — the user must be authenticated with a valid JWT to reach this.
    """
    serializer = ChangePasswordSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)

    new_password = serializer.validated_data['new_password']

    try:
        supabase.auth.admin.update_user_by_id(
            str(request.user.id),
            {'password': new_password}
        )
    except Exception as e:
        logger.error(f"Password change failed for user {request.user.id}: {e}")
        return Response(
            {'error': 'Password change failed. Please try again.'},
            status=status.HTTP_400_BAD_REQUEST
        )

    return Response({'message': 'Password updated successfully.'})
