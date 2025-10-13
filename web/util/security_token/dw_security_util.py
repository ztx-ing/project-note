import json
import time

from web.util.security_token.aes_util import encrypt


class dw_securitys_token:
    def __init__(self, expiration_time, security_context):
        self.expirationTime = expiration_time
        if not isinstance(security_context, dw_security_context):
            raise TypeError(f'Argument must be an instance of dw_security_context, not {type(security_context).__name__}')
        self.context = security_context

    def to_json(self):
        # self.context = self.context.to_json()
        return json.dumps({"expirationTime": self.expirationTime, "context": self.context.__dict__})

class dw_security_context:
    def __init__(self, app_token, user_token, profile):
        self.tokenVerified = True
        self.userVerified = False
        self.appVerified = False
        self.appToken = app_token
        self.userToken = user_token
        self.profile = profile

    def to_json(self):
        return json.dumps(self.__dict__)
def generate_security_token(tenant_name, tenant_sid,tenant_id, user_sid, user_name, user_id, app_token, user_token, effective_minutes=20):
    profile = {
        "tenantName": tenant_name,
        "tenantSid": tenant_sid,
        "tenantId": tenant_id,
        "userSid": user_sid,
        "userName": user_name,
        "userId": user_id
    }
    securitys_context = dw_security_context(user_token=user_token,
                                               app_token=app_token,
                                               profile=profile)

    securitys_token = dw_securitys_token(expiration_time=(int(time.time() * 1000) + effective_minutes * 60000),
                                            security_context=securitys_context)
    return encrypt(securitys_token.to_json())