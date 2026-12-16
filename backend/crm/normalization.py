from urllib.parse import urlsplit
from django.core.exceptions import ValidationError
from django.core.validators import DomainNameValidator

def normalize_domain(value):
    value = (value or '').strip().lower()
    if not value:
        return None
    try:
        parsed = urlsplit(value if '://' in value else '//'+value)
        if parsed.username or parsed.password or parsed.port:
            raise ValueError()
        domain = (parsed.hostname or '').rstrip('.').encode('idna').decode('ascii')
        if domain.startswith('www.'):
            domain = domain[4:]
        DomainNameValidator()(domain)
        return domain
    except (ValueError, UnicodeError, ValidationError):
        raise ValidationError('Enter a valid company domain or website URL.')


def canonical_source(value):
    from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
    parsed = urlsplit(value.strip())
    if parsed.scheme.lower() not in ['http', 'https'] or not parsed.hostname or parsed.username or parsed.password:
        raise ValidationError('Use an http or https source URL without embedded credentials.')
    query = urlencode(sorted((k, v) for k, v in parse_qsl(parsed.query) if not k.lower().startswith('utm_') and k.lower() not in ['fbclid', 'gclid']))
    return urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path.rstrip('/') or '/', query, ''))

def source_key(value):
    import hashlib
    return hashlib.sha256(canonical_source(value).encode()).hexdigest()
