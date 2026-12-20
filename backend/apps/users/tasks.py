from celery import shared_task
from django.core.cache import cache
from django.core.mail import send_mail
from django.conf import settings
import random
import string
import logging

logger = logging.getLogger(__name__)


def generate_otp(length=6):
    """Generate a random numeric OTP string."""
    return ''.join(random.choices(string.digits, k=length))


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def send_verification_email(self, user_id: str, email: str):
    """
    Generate an OTP, store it in Redis, and email it to the user.

    Args:
        user_id: UUID string — used as the Redis key for OTP lookup.
        email: The recipient's email address.
    """
    otp = generate_otp()

    # Store OTP in Redis — expires in 10 minutes
    cache.set(f"otp:email:{user_id}", otp, timeout=600)

    try:
        send_mail(
            subject='Your HireHub verification code',
            message=f'Your verification code is: {otp}\n\nExpires in 10 minutes.',
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[email],
            fail_silently=False,
        )
        logger.info(f"Verification email sent to {email}")
        print(f"\n========================================\n[HIREHUB OTP] Code for {email}: {otp}\n========================================\n")
    except Exception as exc:
        logger.error(f"Failed to send verification email to {email}: {exc}")
        print(f"\n========================================\n[HIREHUB OTP] Code for {email}: {otp}\n========================================\n")
        if not settings.DEBUG:
            raise self.retry(exc=exc)