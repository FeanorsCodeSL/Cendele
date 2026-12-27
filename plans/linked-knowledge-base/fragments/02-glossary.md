# T02 Glossary fragment · Access

## Language

### Access

**Issuer**:
The Hub's private certificate authority. A browser or agent trusts its public certificate and recognizes a renewed serving certificate from the same Hub.
_Avoid_: serving certificate (the short-lived leaf certificate that rotates under the issuer)

**Session**:
The authenticated period after administrator sign-in during which the Hub accepts that browser's protected requests until sign-out or twelve-hour expiry.
_Avoid_: agent session (the separate reporting session opened by a paired Spark agent)
