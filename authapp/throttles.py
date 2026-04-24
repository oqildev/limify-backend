from rest_framework.throttling import SimpleRateThrottle

class PhoneSignupThrottle(SimpleRateThrottle):
    scope = "signup_phone"
    def get_cache_key(self, request, view):
        phone = request.data.get("phone") or ""
        if not phone:
            return None
        return self.cache_format % {"scope": self.scope, "ident": phone}

class IpSignupThrottle(SimpleRateThrottle):
    scope = "signup_ip"
    def get_cache_key(self, request, view):
        ident = self.get_ident(request)
        if not ident:
            return None
        return self.cache_format % {"scope": self.scope, "ident": ident}


class LoginThrottle(SimpleRateThrottle):
    scope = "login"
    def get_cache_key(self, request, view):
        phone = request.data.get("phone") or ""
        if not phone:
            # fallback IP if phone yo'q
            ident = self.get_ident(request)
        else:
            ident = phone
        return self.cache_format % {"scope": self.scope, "ident": ident}


class TutorProfilePatchThrottle(SimpleRateThrottle):
    scope = "tutor_profile_patch"
    def get_cache_key(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return None
        return self.cache_format % {"scope": self.scope, "ident": f"user:{request.user.id}"}


class TutorAssetPostThrottle(SimpleRateThrottle):
    scope = "tutor_asset_post"
    def get_cache_key(self, request, view):
        # Only throttle POST asset mutations (uploads/creates)
        if request.method != "POST":
            return None
        if not request.user or not request.user.is_authenticated:
            return None
        return self.cache_format % {"scope": self.scope, "ident": f"user:{request.user.id}"}
