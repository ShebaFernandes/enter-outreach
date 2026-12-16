"""Keep short-lived OAuth codes and tokens out of local request logs."""
import logging
import re
class RedactOAuthCodes(logging.Filter):
    def filter(self,record):
        text=record.getMessage()
        text=re.sub(r'([?&](?:code|state|access_token|refresh_token|client_secret)=)[^&\s"\']+',r'\1[redacted]',text,flags=re.I)
        record.msg=text;record.args=()
        return True
