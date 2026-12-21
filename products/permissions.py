from rest_framework.permissions import BasePermission, SAFE_METHODS

SELLER_GROUP_NAME = 'seller'


def is_admin_user(user):
    return bool(user and user.is_authenticated and user.is_staff)


def is_seller_user(user):
    return bool(
        user
        and user.is_authenticated
        and user.groups.filter(name=SELLER_GROUP_NAME).exists()
    )


class IsAdminOrReadOnly(BasePermission):
    """Allow anyone to read; only staff/admin users may write."""

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        return is_admin_user(request.user)


class IsSellerOrAdmin(BasePermission):
    """Allow access only to users in the 'seller' group or staff/admin users."""

    def has_permission(self, request, view):
        return is_admin_user(request.user) or is_seller_user(request.user)


class IsAdminOrSellerOwnerOrReadOnly(BasePermission):
    """
    Public read access for active products.
    Admins can manage all products; 'seller' group users can create products
    and modify/delete only their own products.
    """

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        return is_admin_user(request.user) or is_seller_user(request.user)

    def has_object_permission(self, request, view, obj):
        if request.method in SAFE_METHODS:
            return (
                obj.is_active
                or is_admin_user(request.user)
                or (
                    request.user.is_authenticated
                    and obj.seller_id == request.user.id
                )
            )
        return is_admin_user(request.user) or (
            is_seller_user(request.user) and obj.seller_id == request.user.id
        )
