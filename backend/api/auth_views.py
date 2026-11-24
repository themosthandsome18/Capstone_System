from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from rest_framework import status
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from django.db import DatabaseError, OperationalError, connection
from .models import ROLE_ADMIN, ROLE_TOURIST, UserProfile
from .serializers import AuthUserSerializer
from .services import login_admission
from .services.login_client_ip import login_source
from .services.token_lifecycle import issue_token_for, revoke_user_tokens


def get_or_create_profile(user):
    # An account that has no profile gets the one role that reaches no module (the tourist), never the staff's: the superuser alone is
    # the system admin by definition.
    profile, _ = UserProfile.objects.get_or_create(
        user=user,
        defaults={"role": ROLE_ADMIN if user.is_superuser else ROLE_TOURIST},
    )
    return profile


def serialize_auth_payload(user, token=None):
    profile = get_or_create_profile(user)
    payload = {
        "user": AuthUserSerializer(user).data,
    }

    if token:
        payload["token"] = token.key

    # Attach establishment details if applicable
    san_est = user.sanitary_establishments.first()
    if san_est:
        payload["establishment"] = {
            "id": san_est.id,
            "business_name": san_est.business_name,
            "owner_name": san_est.owner_name,
            "permit_number": san_est.permit_number,
            "permit_status": san_est.permit_status,
            "compliance_status": san_est.compliance_status,
            "barangay": san_est.barangay,
            "address": san_est.address,
            "permit_expiry_date": str(san_est.permit_expiry_date) if san_est.permit_expiry_date else "",
            "has_permit": san_est.has_permit,
        }
    
    resort = getattr(user, "resorts", None)
    if resort and resort.exists():
        r = resort.first()
        payload["resort"] = {
            "id": r.resort_id,
            "name": r.resort_name,
            "location": r.location,
        }

    return payload


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
def login_view(request):
    raw_username = request.data.get("username") or ""
    password = request.data.get("password") or ""
    username = raw_username.strip() if isinstance(raw_username, str) else ""
    if not username or not isinstance(password, str) or not password:
        return Response(
            {"detail": "Username and password are required."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    reservation = login_admission.reserve(username, login_source(request))
    names = [username]
    if username.lower() == "sanitary_admin":
        names.append("sanitation_admin")
    elif username.lower() == "sanitation_admin":
        names.append("sanitary_admin")

    # Admission has committed. Password checking holds no admission row locks.
    user = None
    try:
        for name in names:
            try:
                user = authenticate(request, username=name, password=password)
            except OperationalError:
                connection.close()
                user = authenticate(request, username=name, password=password)
            if user:
                break
    except DatabaseError:
        # Leave the conservative pending reservation in place; disclose no DB details.
        raise login_admission.StorageUnavailable() from None

    if not user or not user.is_active:
        login_admission.finalize(reservation, False)
        return Response(
            {"detail": "Invalid username or password."},
            status=status.HTTP_401_UNAUTHORIZED,
        )

    def success_payload():
        current_user, token = issue_token_for(user, record_login=True)
        return Response(serialize_auth_payload(current_user, token))

    # No credential-bearing response escapes before finalization COMMIT succeeds.
    try:
        return login_admission.finalize(reservation, True, on_success=success_payload)
    except AuthenticationFailed as error:
        # Prior-token authentication is disabled here. Return 401 explicitly:
        # DRF would otherwise convert this credential race to a permission 403.
        # Finalization has rolled back; its conservative reservation remains.
        return Response({"detail": error.detail}, status=status.HTTP_401_UNAUTHORIZED)


@api_view(["POST"])
@permission_classes([AllowAny])
def tourist_register_view(request):
    """
    Register a new tourist account from the mobile app.
    """
    full_name = (request.data.get("full_name") or request.data.get("name") or "").strip()
    first_name = (request.data.get("first_name") or "").strip()
    last_name = (request.data.get("last_name") or "").strip()

    if not first_name and full_name:
        parts = full_name.split(" ", 1)
        first_name = parts[0]
        last_name = parts[1] if len(parts) > 1 else ""

    email = (request.data.get("email") or "").strip().lower()
    username = (request.data.get("username") or email or "").strip()
    password = request.data.get("password") or ""
    contact_number = (request.data.get("contact_number") or request.data.get("contact") or "").strip()

    if not username:
        return Response(
            {"detail": "Username or Email is required."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if not password or len(password) < 6:
        return Response(
            {"detail": "Password must be at least 6 characters."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if User.objects.filter(username=username).exists():
        return Response(
            {"detail": "An account with this username or email already exists."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    user = User.objects.create_user(
        username=username,
        email=email,
        password=password,
        first_name=first_name,
        last_name=last_name,
    )
    user.is_active = True
    user.save()

    profile = get_or_create_profile(user)
    profile.role = ROLE_TOURIST
    profile.save()

    current_user, token = issue_token_for(user)
    payload = serialize_auth_payload(current_user, token)
    payload["user"]["contact_number"] = contact_number
    payload["message"] = f"Account created successfully for {full_name or username}!"
    return Response(payload, status=status.HTTP_201_CREATED)


@api_view(["GET"])
def current_user_view(request):
    return Response(serialize_auth_payload(request.user))


@api_view(["POST"])
def logout_view(request):
    revoke_user_tokens(request.user)
    return Response(status=status.HTTP_204_NO_CONTENT)

