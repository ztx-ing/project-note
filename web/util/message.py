#多语系
import configparser
from web.request.TenantTokenUtil import getLanguage

_config = None

def get_message(key,config_file='message.ini'):
    global _config
    if _config is None:
        _config = configparser.ConfigParser()
        _config.read(config_file)
    try:
        message = _config.get(getLanguage(), key)
        if is_unicode(message):
            message = bytes(message, 'utf-8').decode('unicode_escape')
        return message
    except:
        return _config.get('en_US', key)

def is_unicode(text):
    return isinstance(text, str)