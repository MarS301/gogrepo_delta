"""Entry 98: more secret names and shapes, the token in the path of a download link, and a log filter that fails closed."""
import io
import logging
import sys
import time
import unittest
from unittest import mock

import _bootstrap  # noqa: F401
import gogrepo_delta as g

# Names whose value is always hidden, in every shape. (The shapes: ?name=value, 'name': 'value', "name": "value", name: value.)
STRONG_NAMES = ['client_secret', 'refresh_token', 'access_token', 'password', 'token', 'passwd', 'login_code', 'login_token', 'totp_token',
                'login[password]', 'login[_token]', 'login%5Bpassword%5D', 'second_step_authentication[token][letter_1]',
                'x_token', '__token__', 'csrf_token', 'signature', 'x-amz-signature', 'hmac', 'sessionid', 'session_id', 'api_key', 'apikey',
                'APIKEY', 'Passwd', 'Login_Code']
# Short names that are also ordinary words ("status code: 404"): hidden only as name=value and as a quoted pair.
WEAK_NAMES = ['code', 'sig']

# The shape of a real signed download link, with made-up values: the token is a path segment, the rest is not secret.
SIGNED = 'https://gog-cdn-fastly.gog.com/token=nva=1700000000~dirs=6~token=0123456789abcdef0123/secure/offline/111/222/333/4444/setup_game_1.0_%2864bit%29_%2895560%29.exe'
SIGNED_CLEAN = 'https://gog-cdn-fastly.gog.com/token=***/secure/offline/111/222/333/4444/setup_game_1.0_%2864bit%29_%2895560%29.exe'


class SecretNameTests(unittest.TestCase):
    def test_every_strong_name_is_hidden_in_every_shape(self):
        shapes = (('?a=1&%s=VALUE&b=2', '?a=1&%s=***&b=2'),
                  ("{'%s': 'VALUE', 'user': 'me'}", "{'%s': '***', 'user': 'me'}"),
                  ('{"%s": "VALUE", "user": "me"}', '{"%s": "***", "user": "me"}'),
                  ('%s: VALUE and more', '%s: *** and more'))
        for name in STRONG_NAMES:
            for before, after in shapes:
                with self.subTest(name=name, shape=before):
                    self.assertEqual(after % name, g.redact_secrets(before % name))

    def test_the_weak_names_are_hidden_as_pairs_but_not_in_ordinary_text(self):
        for name in WEAK_NAMES:
            with self.subTest(name=name):
                self.assertEqual('?a=1&%s=***&b=2' % name, g.redact_secrets('?a=1&%s=VALUE&b=2' % name))
                self.assertEqual("{'%s': '***'}" % name, g.redact_secrets("{'%s': 'VALUE'}" % name))
                self.assertEqual('status %s: 404' % name, g.redact_secrets('status %s: 404' % name))

    def test_the_login_form_is_hidden_but_not_the_user_name(self):
        self.assertEqual('login[username]=me&login[password]=***&login[_token]=***&login_code=***',
                         g.redact_secrets('login[username]=me&login[password]=hunter2&login[_token]=CSRF1&login_code=123456'))
        self.assertEqual("{'user': 'me', 'passwd': '***', 'login_code': '***', 'login_token': '***'}",
                         g.redact_secrets("{'user': 'me', 'passwd': 'hunter2', 'login_code': 'LC999', 'login_token': 'LT777'}"))

    def test_authorization_headers_of_every_scheme_are_hidden(self):
        for text, expected in (('Authorization: Basic dXNlcjpwYXNz', 'Authorization: Basic ***'),
                               ('Authorization: Bearer abc.def', 'Authorization: Bearer ***'),
                               ('Authorization: Token abc123', 'Authorization: Token ***'),
                               ('Authorization: Digest abc123', 'Authorization: Digest ***'),
                               ('Authorization: rawvalue', 'Authorization: ***'),
                               ("{'Authorization': 'Bearer abc', 'Accept': 'x'}", "{'Authorization': 'Bearer ***', 'Accept': 'x'}"),
                               ("{'authorization': 'Basic abc'}", "{'authorization': 'Basic ***'}")):
            with self.subTest(text=text):
                self.assertEqual(expected, g.redact_secrets(text))

    def test_a_bearer_token_is_hidden_also_without_the_header_name(self):
        self.assertEqual('request with Bearer *** failed', g.redact_secrets('request with Bearer abc.def-1_2= failed'))
        self.assertEqual("headers {'X': 'Bearer ***'}", g.redact_secrets("headers {'X': 'Bearer abc123'}"))

    def test_cookies_are_hidden_as_a_whole(self):
        for text, expected in (('Cookie: gog-al=AAA; sessionid=BBB', 'Cookie: ***'),
                               ('Set-Cookie: gog-al=AAA; Path=/; Secure', 'Set-Cookie: ***'),
                               ("{'Cookie': 'a=b; c=d', 'X': 1}", "{'Cookie': '***', 'X': 1}"),
                               ('set-cookie: a=b', 'set-cookie: ***')):
            with self.subTest(text=text):
                self.assertEqual(expected, g.redact_secrets(text))

    def test_a_value_with_a_quote_inside_is_hidden_to_its_end(self):
        self.assertEqual("{'refresh_token': '***', 'user': 'me'}", g.redact_secrets("{'refresh_token': 'ZZ\"Z', 'user': 'me'}"))
        self.assertEqual("refresh_token='***'", g.redact_secrets("refresh_token='unterminated"))      # no closing quote: hidden to the end of the line


class SignedLinkTests(unittest.TestCase):
    def test_the_token_in_the_path_is_hidden_and_the_rest_of_the_address_stays(self):
        self.assertEqual(SIGNED_CLEAN, g.redact_secrets(SIGNED))
        self.assertEqual('unexpected error fetching md5 data for %s (timeout)' % SIGNED_CLEAN,
                         g.redact_secrets('unexpected error fetching md5 data for %s (timeout)' % SIGNED))
        self.assertEqual('Max retries exceeded with url: /token=***/secure/offline/1/2/3.exe (Caused by X)',
                         g.redact_secrets('Max retries exceeded with url: /token=nva=1~dirs=6~token=0123abcd/secure/offline/1/2/3.exe (Caused by X)'))

    def test_other_signed_path_segments_and_a_token_before_a_query(self):
        self.assertEqual('/token=***/x.exe', g.redact_secrets('/__token__=exp=1~hmac=ab/x.exe'))
        self.assertEqual('/token=***/x.exe', g.redact_secrets('/exp=1~hmac=ab/x.exe'))
        self.assertEqual('/a/token=***?x=1', g.redact_secrets('/a/token=abc?x=1'))
        self.assertEqual('https://cdn.example/f.exe?__token__=***&page=3', g.redact_secrets('https://cdn.example/f.exe?__token__=exp=1~hmac=ab&page=3'))

    def test_a_path_that_only_mentions_the_word_is_not_touched(self):
        for text in ('/secure/offline/setup_token_helper_1.exe', '/a/b=c/d.exe', 'https://api.gog.com/products/1?expand=downloads'):
            with self.subTest(text=text):
                self.assertEqual(text, g.redact_secrets(text))


class OrdinaryTextTests(unittest.TestCase):
    TEXTS = ('downloading id(s)/title(s): {witcher_3}', 'errorcode=5', 'the_code=1', 'token refresh failed: timed out (4 retries left)',
             'refreshing token', 'loading token...', 'status code 404', 'status code: 404', 'error code: 5', 'key=1 id=7 session=abc tokens=5',
             'design=1 design: x', 'Delete gog-token.json and log in again', 'user: me', 'login[username]=me', 'Cookies: 5 saved',
             'https://api.gog.com/products/1207658924?expand=downloads', 'Authorization failed for user me')

    def test_ordinary_text_is_not_touched(self):
        for text in self.TEXTS:
            with self.subTest(text=text):
                self.assertEqual(text, g.redact_secrets(text))

    def test_it_is_safe_to_apply_twice(self):
        samples = list(self.TEXTS) + [SIGNED, '/a/token=abc?x=1', 'token=***abc rest', '?refresh_token=abc&code=def', 'Authorization: Basic abc',
                                      "{'Cookie': 'a=b', 'passwd': 'x'}", 'password: hunter2 and more', 'login%5B_token%5D=CSRF1&sig=1']
        for text in samples:
            with self.subTest(text=text):
                once = g.redact_secrets(text)
                self.assertEqual(once, g.redact_secrets(once))

    def test_a_very_long_line_is_cleaned_quickly(self):
        for line in ('a.' * 50000, 'a-' * 50000, '/' + 'a=b/' * 25000, 'x' * 100000, "'" + 'passwd ' * 15000):
            with self.subTest(start=line[:8]):
                started = time.perf_counter()
                g.redact_secrets(line)
                self.assertLess(time.perf_counter() - started, 20)      # 0.1 s here, about 1.5 s on a machine five times slower; the unbounded prefix took minutes


class Unprintable(object):
    def __str__(self):
        raise RuntimeError('cannot be printed')


class FailClosedTests(unittest.TestCase):
    def record(self, msg, args=None, **kwargs):
        record = logging.LogRecord('x', logging.INFO, __file__, 1, msg, args, None)
        for key, value in kwargs.items():
            setattr(record, key, value)
        return record

    def written(self, record):
        """What a handler with the filter writes for `record`, and what it prints to stderr about its own problems."""
        stream, error_stream = io.StringIO(), io.StringIO()
        handler = logging.StreamHandler(stream)
        handler.setFormatter(logging.Formatter('%(levelname)s %(message)s'))
        handler.addFilter(g.SecretFilter())
        with mock.patch.object(sys, 'stderr', error_stream):
            handler.handle(record)
        return stream.getvalue(), error_stream.getvalue()

    def test_a_record_that_cannot_be_cleaned_is_withheld(self):
        record = self.record('password=%s refresh_token=RT123', ('hunter2',), exc_text='Traceback ... token=ABC', stack_info='stack ... token=ABC')
        with mock.patch.object(g, 'redact_secrets', side_effect=RuntimeError('regex problem')):
            self.assertTrue(g.SecretFilter().filter(record))
        text = record.getMessage()
        self.assertIn('withheld', text)
        self.assertIn('RuntimeError', text)
        for secret in ('hunter2', 'RT123', 'password'):
            self.assertNotIn(secret, text)
        self.assertEqual(record.args, ())
        self.assertEqual((record.exc_info, record.exc_text, record.stack_info), (None, None, None))

    def test_a_record_whose_message_cannot_be_built_is_withheld_and_nothing_leaks_to_stderr(self):
        record = self.record('password=%s refresh_token=RT123 %s', ('hunter2', Unprintable()))
        out, err = self.written(record)
        self.assertIn('withheld', out)
        for secret in ('hunter2', 'RT123'):
            self.assertNotIn(secret, out)
            self.assertNotIn(secret, err)                    # Python's own "Logging error" report prints the message and the arguments
        self.assertEqual('', err)

    def test_the_wrong_number_of_arguments_is_withheld_too(self):
        out, err = self.written(self.record('refresh_token=RT123 needs %s and %s', ('one',)))
        self.assertNotIn('RT123', out + err)
        self.assertIn('withheld', out)
        self.assertEqual('', err)

    def test_a_traceback_that_cannot_be_formatted_is_withheld(self):
        record = self.record('failed', None, exc_info=(1, 2, 3))
        self.assertTrue(g.SecretFilter().filter(record))
        self.assertIn('withheld', record.getMessage())
        self.assertIsNone(record.exc_info)

    def test_a_secret_in_a_traceback_is_hidden(self):
        try:
            raise ValueError('bad request: https://auth.gog.com/token?refresh_token=RT123&x=1')
        except ValueError:
            record = self.record('failed', None, exc_info=sys.exc_info())
        out, err = self.written(record)
        self.assertIn('refresh_token=***&x=1', out)
        self.assertNotIn('RT123', out + err)

    def test_a_secret_in_the_stack_info_is_hidden(self):
        record = self.record('stack', None, stack_info='File "a.py", line 1, in f\n    call(token=abc123)')
        self.assertTrue(g.SecretFilter().filter(record))
        self.assertNotIn('abc123', record.stack_info)
        self.assertIn('token=***', record.stack_info)

    def test_a_clean_record_is_left_exactly_as_it_is_and_a_dirty_one_keeps_its_other_text(self):
        record = self.record('moved %s of %d', ('a.bin', 5))
        self.assertTrue(g.SecretFilter().filter(record))
        self.assertEqual(('moved %s of %d', ('a.bin', 5)), (record.msg, record.args))
        out, err = self.written(self.record('request failed for %s (attempt %d)', (SIGNED, 2)))
        self.assertEqual('INFO request failed for %s (attempt 2)\n' % SIGNED_CLEAN, out)

    def test_both_handlers_still_have_the_filter(self):
        for handler in (g.consoleHandler, g.loggingHandler):
            self.assertTrue(any(isinstance(f, g.SecretFilter) for f in handler.filters), handler)


if __name__ == '__main__':
    unittest.main()
