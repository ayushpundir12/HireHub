from rest_framework.permissions import BasePermission

class IsFullyVerified(BasePermission):
    """
    Blocks access if user hasn't verified their email.
    """
    message = 'Please verify your email to continue.'

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        return request.user.is_email_verified


class IsEmailVerified(BasePermission):
    """
    Only checks email verification.
    """
    message = 'Please verify your email first.'

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        return request.user.is_email_verified
