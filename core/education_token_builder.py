from __future__ import annotations

from .access_token2.AccessToken2 import AccessToken, ServiceApaas, ServiceRtm, ServiceChat
from .access_token2.utils import get_md5


class EducationTokenBuilder:
    @staticmethod
    def _ensure_services():
        # We vendor AccessToken2 + services locally; just a sanity check
        if not (AccessToken and ServiceApaas and ServiceRtm and ServiceChat):
            raise RuntimeError("AccessToken2 services not available.")

    @staticmethod
    def build_room_user_token(app_id: str, app_certificate: str, room_uuid: str, user_uuid: str, role: int, expire: int) -> str:
        EducationTokenBuilder._ensure_services()
        token = AccessToken(app_id, app_certificate, expire=expire)

        chat_user_id = get_md5(user_uuid)
        apaas_service = ServiceApaas(room_uuid, user_uuid, role)
        apaas_service.add_privilege(ServiceApaas.kPrivilegeRoomUser, expire)
        token.add_service(apaas_service)

        rtm_service = ServiceRtm(user_uuid)
        rtm_service.add_privilege(ServiceRtm.kPrivilegeLogin, expire)
        token.add_service(rtm_service)

        chat_service = ServiceChat(chat_user_id)
        chat_service.add_privilege(ServiceChat.kPrivilegeUser, expire)
        token.add_service(chat_service)

        return token.build()

    @staticmethod
    def build_user_token(app_id: str, app_certificate: str, user_uuid: str, expire: int) -> str:
        EducationTokenBuilder._ensure_services()
        token = AccessToken(app_id, app_certificate, expire=expire)
        apaas_service = ServiceApaas(user_uuid=user_uuid)
        apaas_service.add_privilege(ServiceApaas.kPrivilegeUser, expire)
        token.add_service(apaas_service)
        return token.build()

    @staticmethod
    def build_app_token(app_id: str, app_certificate: str, expire: int) -> str:
        EducationTokenBuilder._ensure_services()
        token = AccessToken(app_id, app_certificate, expire=expire)
        apaas_service = ServiceApaas()
        apaas_service.add_privilege(ServiceApaas.kPrivilegeApp, expire)
        token.add_service(apaas_service)
        return token.build()
