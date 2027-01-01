from dataclasses import dataclass, field

@dataclass(frozen=True)
class Credentials:
    client_id: str = field(repr=False)
    client_secret: str = field(repr=False)

    def __post_init__(self):
        for value in (self.client_id, self.client_secret):
            if not isinstance(value, str) or not value.strip():
                raise ValueError('Missing or invalid credentials')
