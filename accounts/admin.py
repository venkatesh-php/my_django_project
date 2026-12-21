from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin

from .emails import send_verification_email
from .models import CustomUser, SocialAccount


@admin.register(CustomUser)
class CustomUserAdmin(UserAdmin):
    model = CustomUser
    actions = ('send_verification_emails',)
    list_display = (
        'email',
        'first_name',
        'last_name',
        'group_list',
        'is_email_verified',
        'is_staff',
        'is_active',
        'date_joined',
    )
    list_filter = ('is_staff', 'is_superuser', 'is_active', 'is_email_verified', 'groups')
    search_fields = ('email', 'first_name', 'last_name', 'phone_number')
    ordering = ('-date_joined',)
    readonly_fields = ('last_login', 'date_joined', 'updated_at')

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related('groups')

    @admin.display(description='Groups')
    def group_list(self, obj):
        return ', '.join(obj.groups.values_list('name', flat=True)) or '-'

    @admin.action(
        description='Send verification email to selected unverified users',
        permissions=('change',),
    )
    def send_verification_emails(self, request, queryset):
        sent = 0
        skipped_verified = 0
        skipped_inactive = 0
        failed = 0
        first_error = None

        for user in queryset:
            if not user.is_active:
                skipped_inactive += 1
                continue
            if user.is_email_verified:
                skipped_verified += 1
                continue
            try:
                send_verification_email(user)
                sent += 1
            except Exception as exc:
                failed += 1
                if first_error is None:
                    first_error = f'{user.email}: {exc}'

        if sent:
            self.message_user(
                request,
                f'Sent verification email to {sent} user(s).',
                level=messages.SUCCESS,
            )
        if skipped_verified or skipped_inactive:
            parts = []
            if skipped_verified:
                parts.append(f'{skipped_verified} already verified')
            if skipped_inactive:
                parts.append(f'{skipped_inactive} inactive')
            self.message_user(
                request,
                f'Skipped {", ".join(parts)}.',
                level=messages.WARNING,
            )
        if failed:
            self.message_user(
                request,
                f'Failed to send {failed} email(s). First error: {first_error}',
                level=messages.ERROR,
            )

    fieldsets = (
        (None, {'fields': ('email', 'password')}),
        (
            'Personal info',
            {'fields': ('first_name', 'last_name', 'phone_number', 'bio')},
        ),
        (
            'Permissions',
            {
                'fields': (
                    'is_email_verified',
                    'is_active',
                    'is_staff',
                    'is_superuser',
                    'groups',
                    'user_permissions',
                )
            },
        ),
        (
            'Important dates',
            {'fields': ('last_login', 'date_joined', 'updated_at')},
        ),
    )

    add_fieldsets = (
        (
            None,
            {
                'classes': ('wide',),
                'fields': (
                    'email',
                    'first_name',
                    'last_name',
                    'password1',
                    'password2',
                    'is_email_verified',
                    'is_staff',
                    'is_active',
                ),
            },
        ),
    )


@admin.register(SocialAccount)
class SocialAccountAdmin(admin.ModelAdmin):
    list_display = ('user', 'provider', 'provider_uid', 'created_at')
    list_filter = ('provider',)
    search_fields = ('user__email', 'provider_uid')
    readonly_fields = ('created_at', 'updated_at')
