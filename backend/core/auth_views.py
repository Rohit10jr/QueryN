"""Sign-in and account views: tokens, signup, email verification, profile, passwords."""

from django.contrib.auth import get_user_model, update_session_auth_hash
from django.contrib.auth.tokens import default_token_generator
from django.db import transaction
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView

from core.services.email import send_password_reset_email, send_verification_email
from core.services.sample_data import provision_sample_connections

from .serializers import (
    EmailTokenObtainPairSerializer,
    PasswordChangeSerializer,
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
    PasswordResetValidateSerializer,
    SignupSerializer,
    UpdateUserProfileSerializer,
)

User = get_user_model()

# from rest_framework.throttling import UserRateThrottle


class EmailTokenObtainPairView(TokenObtainPairView):
    serializer_class = EmailTokenObtainPairSerializer
    permission_classes = [AllowAny]


class FivePerMinuteThrottle(SimpleRateThrottle):
    scope = "signup"

    def get_cache_key(self, request, view):
        # throttle by IP address
        return self.get_ident(request)


class PasswordResetThrottle(SimpleRateThrottle):
    scope = "password_reset"

    def get_cache_key(self, request, view):
        return self.get_ident(request)


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([FivePerMinuteThrottle])
def signup(request):
    serializer = SignupSerializer(data=request.data)
    if serializer.is_valid():
        user = serializer.save()

        # Seed read-only sample DBs (Netflix etc.) so the user can try the
        # agent immediately without connecting their own database. Wrapped in
        # try/except — signup must never fail because provisioning hiccuped.
        try:
            provision_sample_connections(user)
        except Exception:
            import logging

            logging.getLogger(__name__).exception(
                "Failed to provision sample connections for user %s",
                user.pk,
            )

        try:
            send_verification_email(user)
        except Exception:
            return Response(
                {
                    "message": "Account created successfully, but we could not send the verification email right now. Please use the resend verification option."
                },
                status=status.HTTP_201_CREATED,
            )

        return Response(
            {"message": "Account created. Please check your email to verify."},
            status=status.HTTP_201_CREATED,
        )

    return Response(
        {
            "success": False,
            "message": "Signup failed",
            "errors": serializer.errors,
        },
        status=status.HTTP_400_BAD_REQUEST,
    )


@api_view(["POST"])
@throttle_classes([FivePerMinuteThrottle])
def logout(request):
    try:
        refresh_token = request.data.get("refresh")
        token = RefreshToken(refresh_token)
        token.blacklist()
        return Response({"message": "Logged out successfully"})
    except Exception:
        return Response({"error": "Invalid refresh token"}, status=status.HTTP_400_BAD_REQUEST)


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([FivePerMinuteThrottle])
def email_verify(request):
    """Verify an account using a uid/token pair.

    Email verification is intentionally **decoupled from session creation**:
    the user may click the verification link on a different device from the
    one they signed up on, and auto-issuing tokens here would log them in
    where they weren't expecting it (and leave the signup device hanging).
    The caller (frontend) shows a "verified — please log in" state and the
    user logs in explicitly on the device they want to use.
    """
    uid = request.data.get("uid")
    token = request.data.get("token")

    if not uid or not token:
        return Response(
            {"success": False, "message": "UID and Token are required."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        uid_decoded = force_str(urlsafe_base64_decode(uid))
        user = User.objects.get(pk=uid_decoded)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        return Response(
            {"success": False, "message": "Invalid user ID."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if not default_token_generator.check_token(user, token):
        return Response(
            {"success": False, "message": "Invalid or expired token."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    # Idempotent: clicking the link twice still returns success on the second click.
    if not user.email_verified:
        user.is_active = True
        user.email_verified = True
        user.save()

    return Response(
        {
            "success": True,
            "message": "Email verified successfully. You can now log in.",
        }
    )


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([FivePerMinuteThrottle])
def resend_verification(request):
    """Resend verification email if account exists and is unverified."""
    email = request.data.get("email", "").lower()
    try:
        user = User.objects.get(email=email)
    except User.DoesNotExist:
        user = None

    if user and not getattr(user, "email_verified", False):
        try:
            send_verification_email(user)
        except Exception:
            # Generic response anyway — don't reveal send failures to callers.
            pass
    return Response(
        {
            "message": "If the account exists and is not verified, a verification email has been sent."
        }
    )


@api_view(["GET"])
def current_user(request):
    user = request.user
    return Response(
        {
            "id": user.id,
            "email": user.email,
            "first_name": user.first_name,
            "last_name": user.last_name,
            # True for the admin, who may open the model settings.
            "is_admin": user.is_staff,
        }
    )


@api_view(["PUT"])
def update_user_profile(request):
    """
    Update the currently authenticated user's first name and last name.
    Required fields: first_name, last_name
    """
    serializer = UpdateUserProfileSerializer(request.user, data=request.data, partial=True)
    if serializer.is_valid():
        serializer.save()
        return Response(
            {
                "user": {
                    "id": request.user.id,
                    "email": request.user.email,
                    "first_name": request.user.first_name,
                    "last_name": request.user.last_name,
                    # 'username': request.user.username
                },
                "message": "Profile updated successfully",
            },
            status=status.HTTP_200_OK,
        )
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


# ===== PASSWORD RESET ENDPOINTS =====


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([PasswordResetThrottle])
def password_reset(request):
    """
    Forgot password endpoint.
    Sends password reset link to user's email.
    Always returns generic response to prevent user enumeration.
    """
    serializer = PasswordResetRequestSerializer(data=request.data)
    if serializer.is_valid():
        email = serializer.validated_data["email"]
        try:
            user = User.objects.get(email=email)
            send_password_reset_email(user)
        except User.DoesNotExist:
            # Generic response - don't reveal if email exists
            pass
        except Exception:
            # Don't leak send failures either.
            pass

    return Response(
        {"message": "If the account exists, a password reset link has been sent."},
        status=status.HTTP_200_OK,
    )


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([PasswordResetThrottle])
def password_reset_validate(request):
    """
    Validate password reset token before showing reset form.
    Frontend calls this to check if token is valid.
    """
    serializer = PasswordResetValidateSerializer(data=request.data)
    if serializer.is_valid():
        uid = serializer.validated_data["uid"]
        token = serializer.validated_data["token"]

        try:
            uid_decoded = force_str(urlsafe_base64_decode(uid))
            user = User.objects.get(pk=uid_decoded)
        except (TypeError, ValueError, OverflowError, User.DoesNotExist):
            return Response(
                {"valid": False, "message": "Invalid or expired token."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Check token validity
        if default_token_generator.check_token(user, token):
            return Response({"valid": True}, status=status.HTTP_200_OK)
        else:
            return Response(
                {"valid": False, "message": "Invalid or expired token."},
                status=status.HTTP_400_BAD_REQUEST,
            )

    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([PasswordResetThrottle])
def password_reset_confirm(request):
    """
    Reset password with new password.
    Requires valid uid and token. Re-validates token for security.
    """
    serializer = PasswordResetConfirmSerializer(data=request.data)
    if serializer.is_valid():
        uid = serializer.validated_data["uid"]
        token = serializer.validated_data["token"]
        password = serializer.validated_data["password1"]

        try:
            uid_decoded = force_str(urlsafe_base64_decode(uid))
            user = User.objects.get(pk=uid_decoded)
        except (TypeError, ValueError, OverflowError, User.DoesNotExist):
            return Response(
                {"message": "Invalid or expired token."}, status=status.HTTP_400_BAD_REQUEST
            )

        # Re-validate token (security measure)
        if not default_token_generator.check_token(user, token):
            return Response(
                {"message": "Invalid or expired token."}, status=status.HTTP_400_BAD_REQUEST
            )

        # Atomic: the password change and the invalidation of existing refresh
        # tokens must succeed together. Partial state (new password set but old
        # tokens still valid) is a security issue.
        with transaction.atomic():
            user.set_password(password)
            user.save()

            for token in OutstandingToken.objects.filter(user=user):
                BlacklistedToken.objects.get_or_create(token=token)

        return Response({"message": "Password reset successful."}, status=status.HTTP_200_OK)

    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(["POST"])
@permission_classes([IsAuthenticated])  # Requires authentication
@throttle_classes([PasswordResetThrottle])
def password_change(request):
    """
    Authenticated user password change endpoint.
    User must provide old password and new password.
    """
    user = request.user

    serializer = PasswordChangeSerializer(data=request.data)
    if serializer.is_valid():
        old_password = serializer.validated_data["old_password"]
        new_password = serializer.validated_data["new_password1"]

        # Check old password matches
        if not user.check_password(old_password):
            return Response(
                {"old_password": ["Old password is incorrect."]}, status=status.HTTP_400_BAD_REQUEST
            )

        # Set new password
        user.set_password(new_password)
        user.save()

        # Keep user logged in after password change
        update_session_auth_hash(request, user)

        return Response({"message": "Password changed successfully."}, status=status.HTTP_200_OK)

    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
