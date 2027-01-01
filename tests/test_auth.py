import unittest
from avito_manager.auth import Credentials

class CredentialsTests(unittest.TestCase):
    def test_empty_id_rejected(self):
        with self.assertRaises(ValueError):
            Credentials('', 'secret')

    def test_empty_secret_rejected(self):
        with self.assertRaises(ValueError):
            Credentials('id', ' ')

    def test_repr_redacts_credentials(self):
        value = Credentials('private-id', 'private-secret')
        self.assertNotIn('private-id', repr(value))
        self.assertNotIn('private-secret', repr(value))

if __name__ == '__main__':
    unittest.main()
