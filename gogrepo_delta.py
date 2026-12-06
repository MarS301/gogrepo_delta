# -*- coding: utf-8 -*-
# The following code block between #START# and #END#
# generates an error message if this script is called as a shell script.
# Using a "shebang" instead would fail on Windows.
#START#
if False:
    print("Please start this script with a python interpreter: python /path/to/gogrepo_delta.py")
#END#
__appname__ = 'gogrepo_delta.py'
__author__ = 'eddie3,kalanyr,MarS301,claude.ai,chatgpt'
__version__ = '0.5.104'   # 0.5.N: N is the number of the newest entry in CHANGELOG.md (raise it with every new entry)
__url__ = 'https://github.com/MarS301/gogrepo_delta'   # based on gogrepoc by kalanyr, which is based on gogrepo by eddie3

# =============================================================================================
# gogrepo_delta.py - back up your GOG library (a single file, by choice)
#
# Based on gogrepoc by kalanyr, which is based on gogrepo by eddie3. How to use it: README.md.
# Every change, the known issues and how the version number works: CHANGELOG.md (the version is
# 0.5.N, where N is the number of the newest entry there). Places that were changed for an entry
# carry a "Refactoring" comment or docstring.
# =============================================================================================
# Future idea (not implemented): optional plugin hooks for extensions; keep core/base functionality
# in this single file and define a stable extension interface before adding any plugin loader.
# =============================================================================================


# imports
import unicodedata
import ast
import tempfile
import tokenize
import difflib
import os
import stat
import sys
import threading
import atexit
import logging
import html5lib
import pprint
import time
import random
import base64
import zipfile
import hashlib
import getpass
import argparse
import io
import datetime
import shutil
import xml.etree.ElementTree
import copy
import logging.handlers
import ctypes
import requests
import re
import configparser
import textwrap
#import OpenSSL
import platform
import locale
import warnings
import webbrowser
import json
import csv
import zlib
from fnmatch import fnmatch
import email.utils
import psutil
import glob
import tempfile
import errno
minPy3 = [3,10]          # recommended: the version the tests run on
specialPy3=[3,8]         # oldest version that can still start the program (the last one for Windows 7)

def check_python_version(version_info=None, stream=None):
    """Stops (exit status 1) below specialPy3; between specialPy3 and minPy3 it only warns and carries on.
    Refactoring: the old check exited below minPy3 as well, so the specialPy3 branch was dead (3.8 and 3.9 could never start).
    The one call that needs 3.10 (glob root_dir) is gone, see _multi_zip_parts()."""
    version_info = sys.version_info if version_info is None else version_info
    stream = sys.stderr if stream is None else stream
    wanted = "%d.%d" % tuple(minPy3)
    oldest = "%d.%d" % tuple(specialPy3)
    if tuple(version_info[:2]) < tuple(specialPy3):
        print("Your Python version is not supported, please update to " + wanted + "+ if possible and " + oldest + " if not (eg Windows 7 )", file=stream)
        sys.exit(1)
    if tuple(version_info[:2]) < tuple(minPy3):
        print("Warning: Python %d.%d is older than the recommended %s+. It should start, but it is not covered by the tests; please update if you can." % (version_info[0], version_info[1], wanted), file=stream)

check_python_version()

from queue import Queue, Empty
from urllib.parse import urlparse, unquote, urlunparse, parse_qs, urlencode
from itertools import zip_longest
from io import StringIO

if (platform.system() == "Windows"):
    import ctypes.wintypes

def _import_macos_modules():
    """(CoreFoundation, objc) from PyObjC, or (None, None) when it is not installed.
    Refactoring: the import used to be unconditional on macOS, so the program died at start without PyObjC although the README lists it as
    optional. It is only needed for the sleep inhibitor (Wakelock); without it the program runs and the computer may go to sleep."""
    try:
        import CoreFoundation as core_foundation   # CFStringCreateWithCString ...
        import objc as pyobjc                      # pyobjc_id
    except ImportError:
        return None, None
    return core_foundation, pyobjc

CoreFoundation, objc = _import_macos_modules() if platform.system() == "Darwin" else (None, None)

if not ((platform.system() == "Darwin") or (platform.system() == "Windows")):
    try:
        import PyQt5.QtDBus
    except ImportError:
        pass



# optional imports
try:
    from html2text import html2text
except ImportError:
    def html2text(x): return x

# BLAKE3 (entry 38): optional. Without the package the program works exactly as before, MD5 only.
try:
    import blake3 as _blake3
except ImportError:
    _blake3 = None


GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
CREATE_NEW = 0x1
OPEN_EXISTING = 0x3
FILE_BEGIN = 0x0


# ---------------------------------------------------------------------------------------------
# Configuration file (gogrepo_delta.cfg)
# ---------------------------------------------------------------------------------------------
# Two things can be set in the file: the program settings (timeouts, retries, threads, ...) in [settings], and the
# default for every command-line flag (sections [common] and one per command). The settings are read here, when the
# program starts, because the constants further down are built from them. The flag defaults are applied when the
# command line is read (see apply_config_flags). The file is created with all keys and explanations when it is missing.
USER_CONFIG_FILENAME = 'gogrepo_delta.cfg'
USER_CONFIG_ENV_VAR = 'GOGREPO_DELTA_CONFIG'   # use another config file (also used by the tests)


class ConfigError(Exception):
    """The config file cannot be read or holds a value that cannot be used. The message says where and why."""


def user_config_path():
    return os.environ.get(USER_CONFIG_ENV_VAR) or USER_CONFIG_FILENAME


# key, kind, built-in default, smallest allowed value (kinds: int, number = int or decimal, codes = list of HTTP codes,
# choice = one of the words given in place of the smallest value)
SETTINGS = [
    ('log_max_mb', 'int', 180, 1),
    ('log_backups', 'int', 9, 0),
    ('http_retry_count', 'int', 4, 0),
    ('http_retry_delay', 'number', 5, 0),
    ('http_timeout', 'number', 60, 1),
    ('http_no_retry_codes', 'codes', (404, 403), None),
    ('download_chunk_size', 'int', 64 * 1024, 1),
    ('download_threads', 'int', 4, 1),
    ('progress_interval', 'number', 1, 0.1),
    ('resume_save_threshold', 'int', 50, 1),
    ('resume_retry_count', 'int', 3, 0),
    ('summary_max_items', 'int', 15, 1),
    ('max_listed_failures', 'int', 40, 1),
    ('file_replace_attempts', 'int', 5, 1),
    ('file_replace_delay', 'number', 0.2, 0),
    ('token_mode', 'choice', 'encrypted', ('encrypted', 'plain')),
]
SETTING_KEYS = dict((s[0], s) for s in SETTINGS)

# how the settings are grouped and explained in the generated file: one comment per group, the texts in the order of the keys
SETTING_GROUPS = [
    (('log_max_mb', 'log_backups'),
     'log file gogrepo.log: size in MB at which a new file is started; how many old files are kept'),
    (('http_retry_count', 'http_retry_delay', 'http_timeout'),
     'requests to GOG: retries after a failure; seconds between tries, each of them varied at random by up to 20 percent (the original code warns that less than about 10 '
     'seconds between the first and third try gives error 503); seconds without an answer or data before giving up'),
    (('http_no_retry_codes',),
     'HTTP error codes that are final and not retried (503 is left out on purpose: the original code notes that GOG uses '
     'it to ask for a short wait)'),
    (('download_chunk_size', 'download_threads', 'progress_interval'),
     'downloads: bytes read per piece (a piece must arrive within http_timeout seconds); files downloaded at the same '
     'time; seconds between progress lines'),
    (('resume_save_threshold', 'summary_max_items', 'max_listed_failures'),
     'update saves its progress every N games; combined warnings list at most N names; the summary at the end lists at '
     'most N failed items'),
    (('resume_retry_count',),
     'update: a game whose details could not be fetched is kept in the resume manifest and tried again by the next updates; '
     'after this many retries (so after the first try plus N more) it is given up, so that it no longer holds back the '
     'update you asked for. 0 gives it up at once'),
    (('file_replace_attempts', 'file_replace_delay'),
     'saving a file is retried when Windows has it locked for a moment (virus scanner): number of attempts; seconds '
     'between them'),
    (('token_mode',),
     'how the login token file gog-token.json is saved: encrypted (with a password you choose; needs the cryptography '
     'package, without it the token is saved as readable text and a warning says so) or plain (always readable text, no '
     'password: for unattended machines). Only decides how the file is written; an existing file is read as it is. The '
     'environment variable GOGREPO_TOKEN_MODE, if set, wins over this entry'),
]


def format_setting(kind, value):
    return ', '.join(str(v) for v in value) if kind == 'codes' else str(value)


def parse_setting(key, text):
    """The value of a [settings] entry, from its text. Raises ValueError (with the reason) if it cannot be used."""
    kind, minimum = SETTING_KEYS[key][1], SETTING_KEYS[key][3]
    text = text.strip()
    if kind == 'choice':
        if text.lower() not in minimum:
            raise ValueError('%r is not one of: %s' % (text, ', '.join(minimum)))
        return text.lower()
    if kind == 'codes':
        codes = []
        for part in text.replace('\n', ',').split(','):
            part = part.strip()
            if not part:
                continue
            if not part.isdigit() or not 100 <= int(part) <= 599:
                raise ValueError('%r is not an HTTP status code (a number from 100 to 599)' % part)
            codes.append(int(part))
        return tuple(codes)
    try:
        value = int(text) if kind == 'int' or re.fullmatch(r'[+-]?\d+', text) else float(text)
    except ValueError:
        raise ValueError('%r is not %s' % (text, 'a whole number' if kind == 'int' else 'a number'))
    if value != value or value in (float('inf'), float('-inf')):
        raise ValueError('%r is not a usable number' % text)
    if value < minimum:
        raise ValueError('must be at least %s' % minimum)
    return value


def make_config_parser():
    # no % interpolation and no comments after a value, so titles and globs can hold % and # as they are
    return configparser.ConfigParser(interpolation=None, delimiters=('=',), comment_prefixes=('#', ';'),
                                     inline_comment_prefixes=None, empty_lines_in_values=False)


def read_user_config(path=None):
    """The config file as a ConfigParser, or None if there is no such file. Raises ConfigError if it cannot be read."""
    path = path or user_config_path()
    if not os.path.exists(path):
        return None
    parser = make_config_parser()
    try:
        with open(path, encoding='utf-8-sig') as reader:   # utf-8-sig: Notepad may have put a BOM in front
            parser.read_file(reader, source=path)
    except (OSError, UnicodeDecodeError, configparser.Error) as e:
        raise ConfigError('config file %s cannot be read: %s' % (path, e))
    return parser


def load_settings(parser, path=None):
    """(values, problems): the value of every setting (built-in default unless the file gives one) and a list of
    messages for entries that were ignored. Raises ConfigError for an entry whose value cannot be used."""
    path = path or user_config_path()
    values = dict((s[0], s[2]) for s in SETTINGS)
    problems = []
    if parser is not None and parser.has_section('settings'):
        for key, text in parser.items('settings'):
            if key not in SETTING_KEYS:
                problems.append("config file %s: [settings] has no setting '%s', ignored" % (path, key))
            elif text.strip():          # an empty value means: use the built-in default
                try:
                    values[key] = parse_setting(key, text)
                except ValueError as e:
                    raise ConfigError('config file %s: [settings] %s = %s: %s' % (path, key, text.strip(), e))
    return values, problems


def load_config_for_import(path=None):
    """(parser, setting values, problems, error): what the module is loaded with. A config file that cannot be used gives the built-in defaults and
    the text of the error, and does not end the import (0.5.103): the error is raised when the program starts (exit_if_config_error), so that
    importing the module, for a test or a helper, never exits, and `-h` and `--version` work with a bad config, as process_argv says they do."""
    try:
        parser = read_user_config(path)
        values, problems = load_settings(parser, path)
        return parser, values, problems, None
    except ConfigError as e:
        return None, dict((s[0], s[2]) for s in SETTINGS), [], str(e)


# kept: the [languages] section is read further down, where the file name check exists
USER_CONFIG_PARSER, SETTING_VALUES, CONFIG_PROBLEMS, CONFIG_ERROR = load_config_for_import()

# lib mods
# configure logging
LOG_MAX_MB = SETTING_VALUES['log_max_mb']
LOG_BACKUPS = SETTING_VALUES['log_backups']
logFormatter = logging.Formatter("%(asctime)s | %(message)s", datefmt='%H:%M:%S')
fileLogFormatter = logging.Formatter("%(asctime)s | %(levelname)-8s | %(message)s", datefmt='%Y-%m-%d %H:%M:%S')
rootLogger = logging.getLogger('gogrepoc')
rootLogger.setLevel(logging.DEBUG)

# Entry 69: secrets never reach the log. A failed request is logged with its full address, and the address of the token server holds the
# refresh token (and, for the login, the one-time code) in its query string; the error text of requests repeats it.
# Entry 98: more names (the login form, signed download links, headers), the shapes "name: value" and "'name': 'value'", the token of a download
# link that sits in the PATH, and a filter that fails closed (a line that cannot be checked is withheld, not written).
_SECRET_BRACKETS = r'(?:\[|%5B)', r'(?:\]|%5D)'            # login[password] is also written login%5Bpassword%5D in an address
_SECRET_NAMES_STRONG = (
    r'[A-Za-z0-9_.-]{0,40}(?:token|secret|password|passwd|signature|hmac)_*'                 # refresh_token, x_token, __token__, csrf_token, client_secret, ...
    r'|login_code|api[_-]?key|session[_-]?id'
    r'|login' + _SECRET_BRACKETS[0] + r'(?:password|_token)' + _SECRET_BRACKETS[1]
    + r'|second_step_authentication(?:' + _SECRET_BRACKETS[0] + r'[^\]%=&\s]*' + _SECRET_BRACKETS[1] + r')+')
_SECRET_NAMES = r'(?:' + _SECRET_NAMES_STRONG + r'|code|sig)'     # "code" and "sig" are also names in ordinary text ("status code: 404"): only with "="
_SECRET_NAMES_STRONG = r'(?:' + _SECRET_NAMES_STRONG + r')'
_AUTH_SCHEMES = r'(?:Basic|Bearer|Digest|Token|OAuth|Negotiate|NTLM)'
_SECRET_PATTERNS = (
    # a signed download link: .../token=nva=1700000000~dirs=6~token=0123abcd/secure/offline/... (the token is a path segment; keep the rest of the address)
    (re.compile(r'(?i)(?<=/)(?=[^/\s\'"<>?&]*(?<![A-Za-z0-9])(?:token|hmac)=)[^/\s\'"<>?&]+'), r'token=***'),
    (re.compile(r'(?i)(?<![A-Za-z0-9_])(' + _SECRET_NAMES + r'=)(?!\*\*\*(?![A-Za-z0-9*]))[^&\s\'"<>]+'), r'\1***'),                # ?refresh_token=abc&...
    (re.compile(r'(?i)(["\']?' + _SECRET_NAMES + r'["\']?\s*[:=]\s*)(["\'])(?:(?!\2).)*?(?:\2|(?=\n)|\Z)'), r'\1\2***\2'),   # "refresh_token": "abc"
    (re.compile(r'(?i)(?<![A-Za-z0-9_])(' + _SECRET_NAMES_STRONG + r'["\']?\s*:[ \t]*)(?![\"\'*])[^\s,;\'"<>})\]&]+'), r'\1***'),      # password: abc
    (re.compile(r'(?i)\b(Authorization["\']?\s*[:=]\s*["\']?(?:' + _AUTH_SCHEMES + r'[ \t]+)?)[^\s,;\'"<>}]+'), r'\1***'),   # Authorization: Basic abc
    (re.compile(r'(?i)\b(Cookie["\']?\s*[:=]\s*["\']?)[^\r\n\'"]+'), r'\1***'),                                       # Cookie: a=b; c=d, also Set-Cookie: (the \b is inside it)
    (re.compile(r'(?i)\b(Bearer)\s+[A-Za-z0-9._~+/=-]+'), r'\1 ***'),                                              # Authorization header
)

def redact_secrets(text):
    """text with the values of tokens, secrets, codes and passwords replaced by ***."""
    for pattern, replacement in _SECRET_PATTERNS:
        text = pattern.sub(replacement, text)
    return text

class SecretFilter(logging.Filter):
    """Removes secrets from a log record (its message, its traceback and its stack info) before any handler writes it. Never drops a record.
    Fails closed (entry 98): if the record cannot be cleaned, or its message cannot even be built, the line that is written is a fixed note and
    nothing of the original: not the message, not the arguments, not the traceback."""
    def filter(self, record):
        try:
            message = record.getMessage()
            clean = redact_secrets(message)
            if clean != message:
                record.msg, record.args = clean, ()
            if record.exc_info and not record.exc_text:
                record.exc_text = logging.Formatter().formatException(record.exc_info)
            if record.exc_text:
                record.exc_text = redact_secrets(record.exc_text)
            if record.stack_info:
                record.stack_info = redact_secrets(record.stack_info)
        except Exception as e:
            record.msg, record.args = 'log line withheld: it could not be checked for secrets (%s)' % type(e).__name__, ()
            record.exc_info = record.exc_text = record.stack_info = None
        return True
# Entry 0.5.104: the handlers are created here, but attached to the console (and the console set up) by start_logging() when the program starts.
consoleHandler = logging.StreamHandler(sys.stdout)
loggingHandler = logging.handlers.RotatingFileHandler('gogrepo.log', mode='a+', maxBytes = 1024*1024*LOG_MAX_MB , backupCount = LOG_BACKUPS,  encoding='utf-8', delay=True)
loggingHandler.setFormatter(fileLogFormatter)
consoleHandler.setFormatter(logFormatter)
loggingHandler.addFilter(SecretFilter())
consoleHandler.addFilter(SecretFilter())

# logging aliases
info = rootLogger.info
warn = rootLogger.warning
debug = rootLogger.debug
error = rootLogger.error
log_exception = rootLogger.exception

# Repetitive, per-file conditions are logged at DEBUG as they happen and reported
# once, combined, at the end of the run (see note_summarised / flush_summarised).
SUMMARY_MAX_ITEMS = SETTING_VALUES['summary_max_items']
NO_MD5_MESSAGE = ("No MD5 data was available for {count} file(s), so they can only be checked by file size: {items}. "
                  "This is normal for some GOG files (many patches and extras have no MD5). Use -debug for per-file details.")
_summarised = {}
_summarised_lock = threading.Lock()

def note_summarised(key, item, message):
    """Remember that `item` hit the condition `key`. `message` is a format string
    with {count} (and {items} when item names are listed) used for the final summary."""
    debug('%s: %s', key, item)
    with _summarised_lock:
        entry = _summarised.setdefault(key, {'message': message, 'items': []})
        if item not in entry['items']:
            entry['items'].append(item)

def flush_summarised():
    """Emit one combined warning per condition, then forget them."""
    with _summarised_lock:
        pending = list(_summarised.values())
        _summarised.clear()
    for entry in pending:
        items = sorted(entry['items'], key=lambda name: (str(name).lower(), str(name)))       # the worker threads report in any order
        shown = items[:SUMMARY_MAX_ITEMS]
        listing = ', '.join(shown)
        if len(items) > len(shown):
            listing += ' ... and %d more' % (len(items) - len(shown))
        warn(entry['message'].format(count=len(items), items=listing))

_logging_started = False

def start_logging():
    """What the program does for its output when it starts: the console handler is attached (bound to the stdout of the moment), stdout and stderr
    write what their encoding cannot show as escapes, the warnings about the config file are logged, and the exit hook is registered.
    The main block calls it right after the config check; main() and process_argv() do not (the tests call them over and over), and importing the
    module does nothing of it (0.5.104). Calling it twice is the same as calling it once."""
    global _logging_started
    if _logging_started:
        return
    _logging_started = True
    # Refactoring (fix): when output goes to a file or pipe (a scheduled task, "> log.txt"), Windows uses its legacy code
    # page (e.g. cp1252), which cannot hold Chinese, Japanese, ... game titles. Every such log line then failed with a
    # "Logging error" traceback and was lost, and print() crashed the program. Characters the output encoding cannot
    # represent are now written as \uXXXX escapes instead; the log file (always UTF-8) keeps the real characters.
    for _stream in (sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(errors='backslashreplace')
        except (AttributeError, ValueError, OSError):
            pass   # no text stream that can be reconfigured (e.g. pythonw without a console, or replaced by a test runner)
    consoleHandler.setStream(sys.stdout)            # created when the module was loaded: write to the stdout of now
    rootLogger.addHandler(consoleHandler)           # (logging ignores a handler that is attached already)
    for _problem in CONFIG_PROBLEMS:
        warn(_problem)
    atexit.register(flush_summarised)  # safety net for early exits, Ctrl-C and other commands


class RunReport(object):
    """What a command did, for the summary at the end of the run and for the exit status.

    Commands record counts (files downloaded, ...) and failures (a file that could not be downloaded, a game that could
    not be fetched, a file that failed verification, ...). main() logs the summary and exits with status 1 if there were
    failures, so scheduled tasks and scripts can tell that something went wrong."""
    MAX_LISTED_FAILURES = SETTING_VALUES['max_listed_failures']

    def __init__(self):
        self.reset()

    def reset(self, command=None):
        self.command = command
        self.counts = {}        # label -> [amount, bytes]
        self.failures = []      # (what, why)

    def count(self, label, amount=1, size=None):
        entry = self.counts.setdefault(label, [0, 0])
        entry[0] += amount
        if size:
            entry[1] += size

    def fail(self, what, why=''):
        self.failures.append((what, why))

    def exit_status(self):
        return 1 if self.failures else 0

    @staticmethod
    def _folder_of(what):
        parts = re.split(r'[\\/]', what, maxsplit=1)
        return parts[0] if len(parts) == 2 else None

    def _all_in_folders(self):
        return all(self._folder_of(what) for what, _why in self.failures)

    def _log_grouped_failures(self):
        """Over the cap, one line per reason ('missing: 99 files in 14 games') and the games with their counts in a wrapped paragraph,
        instead of 40 file names and 'and 59 more'. Refactoring: the same 99 files were already listed once per file by the command."""
        groups = {}                                   # why -> {folder: number of files}, in order of first appearance
        for what, why in self.failures:
            folder = groups.setdefault(why or '(no reason given)', {})
            folder[self._folder_of(what)] = folder.get(self._folder_of(what), 0) + 1
        for why, folders in groups.items():
            error('      %s: %d file%s in %d game%s' % (why, sum(folders.values()), '' if sum(folders.values()) == 1 else 's',
                                                        len(folders), '' if len(folders) == 1 else 's'))
            names = ['%s (%d)' % (name, count) for name, count in list(folders.items())[:self.MAX_LISTED_FAILURES]]
            for line in textwrap.wrap(', '.join(names), width=100, initial_indent='         ', subsequent_indent='         '):
                error(line)
            if len(folders) > self.MAX_LISTED_FAILURES:
                error('         ... and %d more games (see the messages above)' % (len(folders) - self.MAX_LISTED_FAILURES))

    def log(self, interrupted=False):
        if not (self.counts or self.failures or interrupted):
            return
        info('')
        info('-- summary%s%s' % (': ' + self.command if self.command else '', ' (interrupted, only what was done so far)' if interrupted else ''))
        width = max([len(label) for label in self.counts] + [0])
        for label, (amount, size) in self.counts.items():
            info('   %-*s %d%s' % (width + 1, label + ':', amount, ' (%s)' % pretty_size(size) if size else ''))
        if self.failures:
            error('   FAILED: %d' % len(self.failures))
            if len(self.failures) > self.MAX_LISTED_FAILURES and self._all_in_folders():
                self._log_grouped_failures()
            else:
                for what, why in self.failures[:self.MAX_LISTED_FAILURES]:
                    error('      %s%s' % (what, ': ' + why if why else ''))
                if len(self.failures) > self.MAX_LISTED_FAILURES:
                    error('      ... and %d more (see the messages above)' % (len(self.failures) - self.MAX_LISTED_FAILURES))
        elif not interrupted:
            info('   no failures')


run_report = RunReport()

# filepath constants
GAME_STORAGE_DIR = r'.'
TOKEN_FILENAME = r'gog-token.json'
LEGACY_TOKEN_FILENAME = r'gog-token.dat'  # read-only compatibility; never overwrite or delete
MANIFEST_FILENAME = r'gog-manifest.dat'
RESUME_MANIFEST_FILENAME = r'gog-resume-manifest.dat'
TEMP_EXT = r'.tmp'
BACKUP_EXT = r'.bak'
SERIAL_FILENAME = r'!serial.txt'
INFO_FILENAME = r'!info.txt'


#github API URLs
REPO_HOME_URL = "https://api.github.com/repos/MarS301/gogrepo_delta"   # for selfupdate
NEW_RELEASE_URL = "/releases/latest"
RELEASES_PAGE_URL = "https://github.com/MarS301/gogrepo_delta/releases"   # where selfupdate sends the user; a release address from GitHub is only shown if it starts with this
SELFUPDATE_MAX_BYTES = 1024 * 1024   # selfupdate reads at most this much of GitHub's answer

# GOG URLs
GOG_HOME_URL = r'https://www.gog.com'
GOG_ACCOUNT_URL = r'https://www.gog.com/account'
GOG_LOGIN_URL = r'https://login.gog.com/login_check'
GOG_API_URL = r'https://api.gog.com'

#GOG Galaxy URLs
GOG_AUTH_URL = r'https://auth.gog.com/auth'
GOG_TOKEN_URL = r'https://auth.gog.com/token'
GOG_EMBED_URL = r'https://embed.gog.com'
GOG_GALAXY_REDIRECT_URL = GOG_EMBED_URL + r'/on_login_success'
GOG_CLIENT_ID = '46899977096215655'
GOG_SECRET = '9d85c43b1482497dbbce61f6e4aa173a433796eeae2ca8c5f6129f2dc4de46d9'


# GOG Constants
GOG_MEDIA_TYPE_GAME  = '1'
GOG_MEDIA_TYPE_MOVIE = '2'

# HTTP request settings
HTTP_RETRY_DELAY = SETTING_VALUES['http_retry_delay']   # in seconds #If you reduce this such that the wait between the first and third try is less than 10 seconds, you're gonna have a bad time with the 503 error.
HTTP_RETRY_COUNT = SETTING_VALUES['http_retry_count']
HTTP_TIMEOUT = SETTING_VALUES['http_timeout']
# Refactoring (CPU): size of the pieces a download is read in. It used to be 4 KB, which meant ~1500 loop
# iterations (and, before the watchdog change, ~1500 new threads) per second at 6 MB/s. A download must deliver
# one piece within HTTP_TIMEOUT seconds, so this also sets the slowest usable connection (64 KB / 60 s = ~1.1 KB/s).
DOWNLOAD_CHUNK_SIZE = SETTING_VALUES['download_chunk_size']

HTTP_GAME_DOWNLOADER_THREADS = SETTING_VALUES['download_threads']
DOWNLOAD_PROGRESS_INTERVAL = SETTING_VALUES['progress_interval']   # seconds between two progress lines
HTTP_PERM_ERRORCODES = SETTING_VALUES['http_no_retry_codes'] #503 was in here GOG uses it as a request to wait for a bit when it's under stress. The time out appears to be ~10 seconds in such cases.
USER_AGENT = 'GOGRepoDelta/' + str(__version__)

# Language table that maps two letter language to their unicode gogapi json name
LANG_TABLE = {'en': 'English',   # English
              'bl': '\u0431\u044a\u043b\u0433\u0430\u0440\u0441\u043a\u0438',  # Bulgarian
              'ru': '\u0440\u0443\u0441\u0441\u043a\u0438\u0439',              # Russian
              'gk': '\u0395\u03bb\u03bb\u03b7\u03bd\u03b9\u03ba\u03ac',        # Greek
              'sb': '\u0421\u0440\u043f\u0441\u043a\u0430',                    # Serbian
              'ar': '\u0627\u0644\u0639\u0631\u0628\u064a\u0629',              # Arabic
              'br': 'Portugu\xeas do Brasil',  # Brazilian Portuguese
              'jp': '\u65e5\u672c\u8a9e',      # Japanese
              'ko': '\ud55c\uad6d\uc5b4',      # Korean
              'fr': 'fran\xe7ais',             # French
              #'cn': '\u4e2d\u6587',            # Chinese
              'cz': '\u010desk\xfd',           # Czech
              'hu': 'magyar',                  # Hungarian
              'pt': 'portugu\xeas',            # Portuguese
              'tr': 'T\xfcrk\xe7e',            # Turkish
              'sk': 'slovensk\xfd',            # Slovak
              'nl': 'nederlands',              # Dutch
              'ro': 'rom\xe2n\u0103',          # Romanian
              'es': 'espa\xf1ol',      # Spanish
              'pl': 'polski',          # Polish
              'it': 'italiano',        # Italian
              'de': 'Deutsch',         # German
              'da': 'Dansk',           # Danish
              'sv': 'svenska',         # Swedish
              'fi': 'suomi',           # Finnish
              'no': 'norsk',           # Norsk
              'cn': '\u4e2d\u6587(\u7b80\u4f53)', #Chinese (Simplified)
              'zh': '\u4e2d\u6587(\u7e41\u9ad4)', #Chinese (Traditional)
              'cno' : '\u4e2d\u6587',            # Chinese (Original before Simplified/Traditional Split )
              'es_mx' : 'Espa\u00f1ol (AL)',  # Spanish (Latin American)
              'th': '\u0e44\u0e17\u0e22', #Thai
              'uk': 'y\u043a\u0440\u0430\u0457\u043d\u0441\u044c\u043a\u0430', #Ukranian
              'he': '\u05e2\u05d1\u05e8\u05d9\u05ea' #Hebrew

              }

VALID_OS_TYPES = ['windows', 'linux', 'mac']
MOVIE_OS_TYPE = 'video'              # the os_type of the files of a movie: they belong to no operating system
MOVIE_FOLDER_SUFFIX = '-movie'       # added to the folder name of a movie, so that movies are recognised in the library folder
VALID_LANG_TYPES = list(LANG_TABLE.keys())     # the languages of the [languages] section of the config file are added further down (EXTRA_LANGUAGES)

lineSep = "\n"


DEFAULT_FALLBACK_LANG = 'en'

# ---------------------------------------------------------------------------------------------
# Default operating system and language
#
# Refactoring: used when neither -os/-lang nor -skipos/-skiplang is given, by every command that filters by
# operating system and language (update, download, verify, import, backup). Before, only "update" used this
# computer's OS and locale (detected by taking the first two letters of locale.getlocale(), which is often empty
# on Windows) and all other commands used every operating system and every language.
# Detection never fails: if it cannot find a usable value it falls back to FALLBACK_OS / DEFAULT_FALLBACK_LANG.
# ---------------------------------------------------------------------------------------------
FALLBACK_OS = 'windows'

if platform.system().lower() == "java":
    error("Jython is not currently supported. Let me know if you want Jython support.")
    sys.exit(1)

# Language codes of locale names (ISO 639-1) -> GOG's own codes. Codes that are the same in both are listed too.
_ISO_TO_GOG_LANG = {'en': 'en', 'de': 'de', 'fr': 'fr', 'es': 'es', 'it': 'it', 'pl': 'pl', 'ru': 'ru', 'cs': 'cz', 'hu': 'hu',
                    'nl': 'nl', 'sv': 'sv', 'da': 'da', 'fi': 'fi', 'no': 'no', 'nb': 'no', 'nn': 'no', 'tr': 'tr', 'ja': 'jp',
                    'ko': 'ko', 'sk': 'sk', 'ro': 'ro', 'bg': 'bl', 'el': 'gk', 'sr': 'sb', 'ar': 'ar', 'th': 'th', 'uk': 'uk',
                    'he': 'he', 'pt': 'pt', 'zh': 'cn'}
# The same for the English language names Windows uses in locale names ("German_Germany")
_WINDOWS_LANG_NAMES = {'english': 'en', 'german': 'de', 'french': 'fr', 'spanish': 'es', 'italian': 'it', 'polish': 'pl',
                       'russian': 'ru', 'czech': 'cz', 'hungarian': 'hu', 'dutch': 'nl', 'swedish': 'sv', 'danish': 'da',
                       'finnish': 'fi', 'norwegian': 'no', 'turkish': 'tr', 'japanese': 'jp', 'korean': 'ko', 'slovak': 'sk',
                       'romanian': 'ro', 'bulgarian': 'bl', 'greek': 'gk', 'serbian': 'sb', 'arabic': 'ar', 'thai': 'th',
                       'ukrainian': 'uk', 'hebrew': 'he', 'portuguese': 'pt', 'chinese': 'cn'}
_TRADITIONAL_CHINESE_MARKERS = ('tw', 'hk', 'mo', 'hant', 'taiwan', 'hong kong', 'macao', 'macau', 'traditional')

def gog_language_from_locale_name(name):
    """GOG language code for a locale name such as 'de_DE.UTF-8', 'pt_BR', 'zh_TW' or 'German_Germany'; None if unknown."""
    if not isinstance(name, str):
        return None
    base = name.strip().split('.')[0].split('@')[0]
    if not base or base.upper() in ('C', 'POSIX'):
        return None
    parts = re.split(r'[_-]', base, maxsplit=1)
    lang = parts[0].strip().lower()
    region = parts[1].strip().lower() if len(parts) > 1 else ''
    if lang in ('zh', 'chinese') or lang.startswith('chinese'):
        traditional = any(marker in region or marker in lang for marker in _TRADITIONAL_CHINESE_MARKERS)
        code = 'zh' if traditional else 'cn'
    elif lang in ('pt', 'portuguese'):
        code = 'br' if (region.startswith('br') or 'brazil' in region) else 'pt'
    else:
        code = _ISO_TO_GOG_LANG.get(lang) or _WINDOWS_LANG_NAMES.get(lang)
    return code if code in VALID_LANG_TYPES else None

def detect_os(system_name=None):
    """Return (os, source): the GOG name of this computer's operating system ('windows', 'linux' or 'mac') and
    'detected', or (FALLBACK_OS, 'fallback') if platform.system() fails or names something else."""
    try:
        name = (platform.system() if system_name is None else system_name).strip().lower()
        if name == 'darwin':
            return 'mac', 'detected'
        if name in VALID_OS_TYPES:
            return name, 'detected'
    except Exception:
        pass
    return FALLBACK_OS, 'fallback'

def _windows_ui_locale_name():
    """Windows only: locale name of the display language, e.g. 'de_DE'. locale.getlocale() usually has no value on Windows."""
    if platform.system() != 'Windows':
        return None
    return locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage())

def _default_locale_name():
    """locale.getdefaultlocale(), which is deprecated (and removed in Python 3.15), so it is only a last resort."""
    getdefaultlocale = getattr(locale, 'getdefaultlocale', None)
    if getdefaultlocale is None:
        return None
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        return getdefaultlocale()[0]

def detect_lang():
    """Return (language, source): the GOG language code of the user's locale and where it came from, or
    (DEFAULT_FALLBACK_LANG, 'fallback') if no source gives a language GOG offers."""
    sources = (('system locale', lambda: locale.getlocale()[0]),
               ('Windows display language', _windows_ui_locale_name),
               ('default locale', _default_locale_name))
    for label, get_name in sources:
        try:
            code = gog_language_from_locale_name(get_name())
        except Exception:
            code = None
        if code in VALID_LANG_TYPES:
            return code, label
    return DEFAULT_FALLBACK_LANG, 'fallback'

def media_of(item):
    """GOG_MEDIA_TYPE_GAME or GOG_MEDIA_TYPE_MOVIE of a manifest item (items of old manifests have no media_type: games)."""
    return str(getattr(item, 'media_type', None) or GOG_MEDIA_TYPE_GAME)


def os_selected(entry, os_list):
    """True if a file entry belongs to one of the operating systems in os_list. The files of a movie (os_type 'video') belong to none and
    to all: a movie is chosen when the manifest is made (update -movies), never by -os."""
    return entry.os_type == MOVIE_OS_TYPE or entry.os_type in os_list


def parse_size_text(text):
    """Bytes of a size as GOG's details show it ('1.4 GB', '675 MB'), 0 if it cannot be read."""
    match = re.match(r'^\s*([0-9]+(?:[.,][0-9]+)?)\s*([KMGT]?B)\s*$', str(text or ''), re.IGNORECASE)
    if not match:
        return 0
    return int(float(match.group(1).replace(',', '.')) * 1024 ** {'B': 0, 'KB': 1, 'MB': 2, 'GB': 3, 'TB': 4}[match.group(2).upper()])


def movie_quality_rank(label):
    """A number to order the quality labels of GOG's movies: 1080p is 1080, 4k is 2160, dvd is taken as 576; 0 for a label that is not known."""
    label = (label or '').strip().lower()
    match = re.fullmatch(r'(\d{3,4})p', label)
    if match:
        return int(match.group(1))
    match = re.fullmatch(r'(\d+)k', label)
    if match:
        return {'2': 1440, '4': 2160, '8': 4320}.get(match.group(1), 0)
    return 576 if label == 'dvd' else 0


def parse_movie_quality(text):
    """The -moviequality value as a list of tokens, in the order of preference: 'best', 'all', 'max:<quality>' (the best that is not above
    that quality) or a quality name such as '1080p', '720p', 'dvd'. Raises ValueError with the reason for a value that makes no sense."""
    tokens = [part.strip().lower() for part in str(text if text is not None else '').split(',') if part.strip()]
    if not tokens:
        raise ValueError("-moviequality needs a value, for example best, all, 1080p or 1080p,720p")
    for token in tokens:
        if token in ('best', 'all'):
            continue
        if token.startswith('max:'):
            if movie_quality_rank(token[4:]) <= 0:
                raise ValueError("-moviequality %s: '%s' is not a quality I can compare (use for example 1080p, 720p, 4k)" % (token, token[4:]))
        elif not re.fullmatch(r'[a-z0-9]+', token):
            raise ValueError("-moviequality: '%s' is not a quality name (use for example best, all, 1080p, 720p, dvd, max:1080p)" % token)
    return tokens


def choose_movie_videos(videos, tokens):
    """(chosen, fell_back): the video variants (dicts with 'label', 'rank', 'size_bytes') that the tokens ask for. The tokens are tried in order and
    the first that finds something decides; if none does, the best variant is taken (a movie is never left without its video)."""
    if not videos:
        return [], False
    def best(candidates):
        return max(candidates, key=lambda video: (video['rank'], video['size_bytes']))
    for token in tokens:
        if token == 'all':
            return list(videos), False
        if token == 'best':
            return [best(videos)], False
        if token.startswith('max:'):
            limit = movie_quality_rank(token[4:])
            fitting = [video for video in videos if 0 < video['rank'] <= limit]
            if fitting:
                return [best(fitting)], False
        else:
            same = [video for video in videos if video['label'] == token]
            if same:
                return same, False
    return [best(videos)], True


MOVIE_FILE_KEY = re.compile(r'^(?P<lang>[a-z]+?)\d+(?P<kind>[a-z]+)\d*$')      # the last part of a movie file's address: en1video1, en1patch1


def prepare_movie_downloads(raw_downloads, lang_list, quality_tokens, title=''):
    """Turns the flat `downloads` list of a movie's details (dicts with manualUrl, name, size) into the structure of a game
    ([[language name, {os type: [downloads]}]]), so that filter_downloads does the rest, and chooses what to take: the wanted languages (English if
    the movie has none of them, any language if it has no English either) and, of the video variants (the ones named like 'Title (1080p)'), those
    that quality_tokens ask for. Everything that is not a video, such as the subtitles, is always taken. Returns (downloads, language codes)."""
    groups, order = {}, []
    for entry in raw_downloads or []:
        match = MOVIE_FILE_KEY.match(str(entry.get('manualUrl', '')).rstrip('/').rsplit('/', 1)[-1])
        code, kind = (match.group('lang'), match.group('kind')) if match else ('en', 'other')
        if code not in LANG_TABLE:
            warn("movie '%s': a file with the unknown language code '%s' is skipped" % (title, code))
            continue
        if code not in groups:
            groups[code] = []
            order.append(code)
        groups[code].append((kind, entry))
    if not order:
        return [], []
    chosen_codes = [code for code in order if code in lang_list]
    if not chosen_codes:
        chosen_codes = ['en'] if 'en' in order else list(order)
        info("movie '%s' is not offered in the wanted language(s): taking %s" % (title, ', '.join(LANG_TABLE[code] for code in chosen_codes)))
    result = []
    for code in chosen_codes:
        videos = []
        for kind, entry in groups[code]:
            if kind == 'video':
                label = re.search(r'\(([^()]*)\)\s*$', str(entry.get('name', '')))
                label = label.group(1).strip().lower() if label else ''
                videos.append({'entry': entry, 'label': label, 'rank': movie_quality_rank(label), 'size_bytes': parse_size_text(entry.get('size'))})
        chosen, fell_back = choose_movie_videos(videos, quality_tokens)
        if fell_back:
            info("movie '%s': none of the wanted qualities is offered, taking the best (%s)" % (title, chosen[0]['label'] or chosen[0]['entry'].get('name')))
        keep = set(id(video['entry']) for video in chosen)
        files = [dict(entry, version='') for kind, entry in groups[code] if kind != 'video' or id(entry) in keep]
        result.append([LANG_TABLE[code], {MOVIE_OS_TYPE: files}])
    return result, chosen_codes


def languages_of(entry):
    """The languages an installer entry serves: its own and the ones in other_langs. GOG offers some installers for several languages although the file is the same; update stores
    such a file once, under the first language, and remembers the others in other_langs (0.5.95), so that every one of those languages finds it."""
    return (entry.lang,) + tuple(getattr(entry, 'other_langs', None) or ())


def filter_languages(entries, valid_langs, fallback_lang=None):
    """Entries (objects with .lang and .os_type) that are in one of valid_langs (their own language or one of their other_langs, see languages_of).

    With fallback_lang (a GOG language name such as 'English'), every operating system for which `entries` has
    none of the wanted languages gets its fallback_lang entries instead. So a game that only has an English
    Linux installer still gives you that installer when you asked for German, while a game that has a German
    installer gives you only the German one. Used for the default language; an explicit -lang stays strict."""
    if not fallback_lang:
        return [entry for entry in entries if entry.os_type == MOVIE_OS_TYPE or any(lang in valid_langs for lang in languages_of(entry))]     # a movie's language was chosen when the manifest was made
    covered = set(entry.os_type for entry in entries if any(lang in valid_langs for lang in languages_of(entry)))
    return [entry for entry in entries
            if entry.os_type == MOVIE_OS_TYPE or any(lang in valid_langs for lang in languages_of(entry)) or (fallback_lang in languages_of(entry) and entry.os_type not in covered)]

def apply_os_lang_defaults(args, keep_everything=False):
    """Fill in args.os and args.lang for the commands that filter by operating system and language.

    -os / -lang given (also in the config file): used as they are; the value `all` was turned into every operating system / language when the arguments were checked.
    Only -skipos / -skiplang given: every os / language except those.
    Neither: this computer's operating system and the user's language (windows / en if they cannot be detected) - except for `update` (keep_everything): the manifest records everything
    that GOG offers, and download, verify, import and backup choose when they read it (0.5.94; before, update kept only this computer's system and language).
    Refactoring: replaces five copies of this logic in main() that disagreed about the default."""
    if not args.os:
        if args.skipos:
            args.os = [x for x in VALID_OS_TYPES if x not in args.skipos]
        elif keep_everything:
            args.os = list(VALID_OS_TYPES)
            info("no -os given, keeping every operating system (%s). Use -os to keep fewer, e.g. -os windows linux" % ', '.join(args.os))
        else:
            os_name, source = detect_os()
            args.os = [os_name]
            info("no -os given, using %s (%s). Use -os to choose, e.g. -os windows linux mac" %
                 (os_name, "the operating system of this computer" if source == 'detected' else "fallback, the operating system could not be detected"))
    args.lang_fallback = None   # a language to use for games/systems that have none of the wanted languages
    if not args.lang:
        if args.skiplang:
            args.lang = [x for x in VALID_LANG_TYPES if x not in args.skiplang]
        elif keep_everything:
            args.lang = list(VALID_LANG_TYPES)
            info("no -lang given, keeping every language. Use -lang to keep fewer, e.g. -lang en de")
        else:
            lang, source = detect_lang()
            args.lang = [lang]
            if lang != DEFAULT_FALLBACK_LANG:
                args.lang_fallback = DEFAULT_FALLBACK_LANG
            info("no -lang given, using %s (%s)%s. Use -lang to choose, e.g. -lang en de" %
                 (lang, ("from your system: " + source) if source != 'fallback' else "fallback, the system language could not be detected",
                  ", with %s for games that have no version in that language" % LANG_TABLE[DEFAULT_FALLBACK_LANG] if args.lang_fallback else ""))


# These file types don't have md5 data from GOG
SKIP_MD5_FILE_EXT = ['.txt','.zip','.jpg','.pdf','.png','.rar','.mp4'] #Removed tar.gz as it can have md5s and is actually parsed as .gz so wasn't working, Removed '' as some data files do now have MD5s and this is a wortwhile tradeoff, Left .zip despite a very small number having MD5s as most don't and we verify zip correctness anyway
for i in range(1,21):
    n = i
    a = "." + "%03d"%n
    SKIP_MD5_FILE_EXT.append(a)

INSTALLERS_EXT = ['.exe','.bin','.dmg','.pkg','.sh']

MD5_DIR_NAME = '!md5_xmls'
ORPHAN_DIR_NAME = '!orphaned'
DOWNLOADING_DIR_NAME = '!downloading'
PROVISIONAL_DIR_NAME = '!provisional'
IMAGES_DIR_NAME = '!images'

ORPHAN_DIR_EXCLUDE_LIST = [ORPHAN_DIR_NAME,DOWNLOADING_DIR_NAME,IMAGES_DIR_NAME, MD5_DIR_NAME, '!misc', ]
ORPHAN_FILE_EXCLUDE_LIST = [INFO_FILENAME, SERIAL_FILENAME]
RESUME_SAVE_THRESHOLD = SETTING_VALUES['resume_save_threshold']
RESUME_RETRY_COUNT = SETTING_VALUES['resume_retry_count']

RESUME_MANIFEST_SYNTAX_VERSION = 1

token_lock = threading.RLock()
MISSING_FILES_LISTED = 3     # verify names up to this many missing files per game; more are reported as one line per game

class AuthExpired(SystemExit):
    """The token cannot be renewed: the user has to log in again.
    It is a SystemExit (exit status 1) on purpose: in the main thread it ends the program exactly like the sys.exit(1) it replaces, and no
    'except Exception' in between can swallow it. A download worker thread catches it explicitly (see _download_worker); before, the
    SystemExit silently ended that thread only and the run reported 'a download thread stopped unexpectedly'."""
    def __init__(self):
        SystemExit.__init__(self, 1)

WINDOWS_PREALLOCATION_FS = ["NTFS","exFAT","FAT32"]
POSIX_PREALLOCATION_FS = ["exfat","vfat","ntfs","btrfs", "ext4", "ocfs2", "xfs"] #May need to exempt NTFS because of reported hangs on remote drives, but should check if that's because of NFS or similar first



#request wrapper
RETRY_AFTER_MAX = 300   # seconds: the longest wait we accept when GOG sends a Retry-After header
_RETRYABLE_REQUEST_ERRORS = (requests.HTTPError, requests.URLRequired, requests.Timeout, requests.ConnectionError,
                             requests.exceptions.SSLError, requests.exceptions.ChunkedEncodingError)

def _seconds_text(seconds):
    """'5' for 5, '2.5' for 2.5 and '4.7' for 4.73918: at most one decimal (the retry messages used %d, which showed a decimal setting wrongly)."""
    return ('%.1f' % seconds).rstrip('0').rstrip('.')

RETRY_JITTER = 0.2     # every wait before a retry is HTTP_RETRY_DELAY plus or minus up to this fraction (0.2: 5 s becomes anything from 4 to 6 s)

def _jittered(seconds):
    """seconds, varied at random by up to RETRY_JITTER in both directions, so that threads that failed together do not all try again together."""
    if RETRY_JITTER <= 0 or seconds <= 0:
        return seconds
    return seconds * random.uniform(1 - RETRY_JITTER, 1 + RETRY_JITTER)

def _retry_after_seconds(response):
    """The wait (in seconds) that a Retry-After header asks for, as a number or an HTTP date; None if absent or unusable.
    Never more than RETRY_AFTER_MAX."""
    try:
        value = response.headers.get('Retry-After')
    except AttributeError:
        return None
    if not value:
        return None
    value = str(value).strip()
    try:
        seconds = float(value)
    except ValueError:
        try:
            when = email.utils.parsedate_to_datetime(value)
            if when.tzinfo is None:
                when = when.replace(tzinfo=datetime.timezone.utc)
            seconds = (when - datetime.datetime.now(datetime.timezone.utc)).total_seconds()
        except (TypeError, ValueError, IndexError, OverflowError):
            return None
    if seconds != seconds or seconds < 0:     # NaN or in the past
        return None
    return min(seconds, RETRY_AFTER_MAX)

def _retry_wait(error_):
    """How long to wait before trying again: HTTP_RETRY_DELAY varied by up to 20 percent (_jittered), or the server's Retry-After if that is
    longer (never shortened: the server asked for at least that)."""
    wait = _jittered(HTTP_RETRY_DELAY)
    response = getattr(error_, 'response', None)
    if response is not None:                  # not "if response": a Response is false for an error status
        asked = _retry_after_seconds(response)
        if asked is not None:
            wait = max(wait, asked)
    return wait

def network_problem_text(error_):
    """One short, friendly line for an error that is a network problem or a busy or broken GOG (the kind that is gone later); None for any
    other error. The host is named when it is known."""
    request_ = getattr(error_, 'request', None)
    if request_ is None:
        request_ = getattr(getattr(error_, 'response', None), 'request', None)
    try:
        host = urlparse(request_.url).hostname or ''
    except (AttributeError, ValueError):
        host = ''
    where = host or 'GOG'
    if isinstance(error_, requests.exceptions.Timeout):
        return 'Network problem: %s did not answer in time. Please check your internet connection and try again later.' % where
    if isinstance(error_, requests.exceptions.ConnectionError):
        return 'Network problem: could not connect to %s. Please check your internet connection and try again later.' % where
    if isinstance(error_, requests.exceptions.ChunkedEncodingError):
        return 'Network problem: the connection to %s was interrupted. Please check your internet connection and try again later.' % where
    if isinstance(error_, requests.HTTPError):
        status = getattr(error_.response, 'status_code', None)
        if status is not None and (status >= 500 or status in (408, 429)):
            return 'GOG is busy or not working right now (error %d from %s). Please try again later.' % (status, where)
    return None

def log_fatal_request_error(error_):
    """The end of a run that a failed request stopped (called inside the except block). A network problem gets its friendly line and a hint
    instead of a page of traceback; with -debug, and for every other error, the traceback is logged as before."""
    text = network_problem_text(error_)
    if text is not None:
        error(text)
    if text is None or rootLogger.isEnabledFor(logging.DEBUG):
        log_exception('fatal...')
    else:
        error('Run the command again with -debug to see the technical details.')

def _send_with_retries(session, send, retries, delay, quiet_statuses=(), no_retry_statuses=()):
    """The retry loop behind request() and request_head(). send() performs one attempt and returns the response.
    Same rules as before: HTTP_PERM_ERRORCODES (and no_retry_statuses) are raised at once, every other failure is tried again up to
    `retries` times after HTTP_RETRY_DELAY seconds (longer if the server sends Retry-After), then raised. A loop instead of a call to itself."""
    if delay is not None:
        time.sleep(delay)
    while True:
        renew_token(session)
        try:
            response = send()
            response.raise_for_status()
            return response
        except _RETRYABLE_REQUEST_ERRORS as e:
            status = e.response.status_code if isinstance(e, requests.HTTPError) and e.response is not None else None
            if status is not None and (status in HTTP_PERM_ERRORCODES or status in no_retry_statuses):  # do not retry these HTTP codes
                if status in quiet_statuses:  # caller handles (and reports) this status itself
                    debug('request failed: %s.  will not retry.', e)
                else:
                    warn('request failed: %s.  will not retry.', e)
                raise
            if retries <= 0:
                raise
            wait = _retry_wait(e)
            warn('request failed: %s (%d retries left) -- will retry in %ss...' % (e, retries, _seconds_text(wait)))
            retries -= 1
            time.sleep(wait)

def request(session,url,args=None,byte_range=None,retries=HTTP_RETRY_COUNT,delay=None,stream=False,data=None,quiet_statuses=(),no_retry_statuses=()):
    """Performs web request to url with optional retries, delay, and byte range.
    """
    def send():
        if data is not None:
            if byte_range is not None:
                return session.post(url, params=args, headers= {'Range':'bytes=%d-%d' % byte_range},timeout=HTTP_TIMEOUT,stream=stream,data=data)
            return session.post(url, params=args,stream=stream,timeout=HTTP_TIMEOUT,data=data)
        if byte_range is not None:
            return session.get(url, params=args, headers= {'Range':'bytes=%d-%d' % byte_range},timeout=HTTP_TIMEOUT,stream=stream)
        return session.get(url, params=args,stream=stream,timeout=HTTP_TIMEOUT)
    return _send_with_retries(session, send, retries, delay, quiet_statuses, no_retry_statuses)

#Request Head weapper
def request_head(session,url,args=None,retries=HTTP_RETRY_COUNT,delay=None,allow_redirects=True):
    """Performs web head request to url with optional retries, delay,allow_redirects
    """
    def send():
        return session.head(url, params=args,timeout=HTTP_TIMEOUT, allow_redirects=allow_redirects)
    return _send_with_retries(session, send, retries, delay)


def _token_refresh_error_is_temporary(error_):
    """A refresh that failed because of the network or a server that is down or busy is worth another try, and says nothing about the
    login. Anything else (GOG refuses the refresh token, a missing field, ...) means: log in again."""
    if isinstance(error_, requests.HTTPError):
        status = getattr(error_.response, 'status_code', None)
        return status is not None and (status >= 500 or status in (408, 429))
    return isinstance(error_, (requests.Timeout, requests.ConnectionError, requests.exceptions.ChunkedEncodingError))

def renew_token(session,retries=HTTP_RETRY_COUNT,delay=None):
    """Refresh the access token if it expires within 5 minutes. token_lock stays held while waiting for a retry on purpose: every other
    thread needs the new token as well, and this way only one of them asks GOG.
    A refresh that fails for a temporary reason (network, timeout, GOG answering 5xx, 408 or 429) is tried again `retries` times and then the
    error is raised like that of any other request. Only a refusal (or an unusable answer) raises AuthExpired: then the login is gone."""
    with token_lock:
        if delay is not None:
            time.sleep(delay)
        token = getattr(session, 'token', None)
        if token is None:
            return                              # Not a Token based session
        while True:
            time_now = time.time()
            if time_now + 300 <= token['expiry']:
                return                          # still valid (or another thread has just refreshed it)
            info('refreshing token')
            try:
                token_response = session.get(GOG_TOKEN_URL,params={'client_id':GOG_CLIENT_ID ,'client_secret':GOG_SECRET, 'grant_type': 'refresh_token','refresh_token': token['refresh_token']},timeout=HTTP_TIMEOUT)
                token_response.raise_for_status()
                token_json = token_response.json()
                if not isinstance(token_json, dict):
                    raise ValueError('unexpected answer from the token server')
            except Exception as e:
                if _token_refresh_error_is_temporary(e):
                    if retries <= 0:
                        error('Could not renew the token: GOG could not be reached or did not answer properly. The login itself is not affected.')
                        raise
                    wait = _retry_wait(e)
                    warn('token refresh failed: %s (%d retries left) -- will retry in %ss...' % (e, retries, _seconds_text(wait)))
                    retries -= 1
                    time.sleep(wait)
                    continue
                error(e)
                error('Could not renew token, Please login again.')
                raise AuthExpired()
            for item in token_json:
                token[item] = token_json[item]
            token['expiry'] = time_now + token_json['expires_in']
            save_token(token)
            session.headers['Authorization'] = "Bearer " + token['access_token']
            info('refreshed token')
            return


# --------------------------
# Helper types and functions
# --------------------------
def _multi_zip_parts(item_name, item_file):
    """Names (no folder) of the files next to item_file that share the base name of item_name, like 'x.zip.001', 'x.zip.002'.
    Refactoring: replaces glob.glob(..., root_dir=...), which exists only from Python 3.10 (TypeError on 3.8 / 3.9)."""
    pattern = os.path.join(glob.escape(os.path.dirname(item_file)), glob.escape(os.path.splitext(item_name)[0]) + ".*")
    return [os.path.basename(found) for found in glob.glob(pattern)]

def get_fs_type(path,isWindows=False):
    path = os.path.realpath(path) #We need the real location for this
    partition = {}
    for part in psutil.disk_partitions(all=True):
        partition[part.mountpoint] = part.fstype
    if path in partition:
        return partition[path]
    splitpath = path.split(os.sep)
    for i in range(len(splitpath),0,-1):
        if isWindows:
            path = os.sep.join(splitpath[:i]) + os.sep
            if path in partition:
                return partition[path]
        else:
            path = os.sep.join(splitpath[:i])
            if path in partition:
                return partition[path]
    if not isWindows and os.sep in partition:
        # Refactoring: the loop above stops before it joins zero parts, so the root mount '/' was never tried and every folder on the
        # root file system was reported as "unknown" (no preallocation, e.g. in a container or on a one-partition install).
        return partition[os.sep]
    return "unknown"

class AttrDict(dict):
    def __init__(self, **kw):
        self.update(kw)

    def __getattr__(self, key):
        try:
            return self[key]
        except KeyError:
            raise AttributeError(key)

    def __setattr__(self, key, val):
        self[key] = val

class ConditionalWriter(object):
    """File writer that only updates file on disk if contents chanaged"""

    def __init__(self, filename):
        self._buffer = None
        self._filename = filename

    def __enter__(self):
        self._buffer = tmp = StringIO()
        return tmp

    def __exit__(self, _exc_type, _exc_value, _traceback):
        if _exc_type is not None:
            return False        # Refactoring: the body failed, so the buffer is incomplete; never put it on disk (the exception goes on)
        tmp = self._buffer
        if tmp:
            tmp.seek(0)

            file_changed = not os.path.exists(self._filename)
            if not file_changed:
                with open(self._filename, mode='r', encoding='utf-8') as orig: #Universal newlines are not used here because we need to be aware of the actual line ends
                    for (new_chunk, old_chunk) in zip_longest(tmp, orig):
                        if new_chunk != old_chunk:
                            file_changed = True
                            break

            if file_changed:
                if os.path.exists(self._filename):
                    # Refactoring: an existing file is replaced atomically (and keeps its permissions), so a crash cannot leave it truncated
                    def write_buffer(w):
                        tmp.seek(0)
                        shutil.copyfileobj(tmp, w)
                    try:
                        atomic_write_text(self._filename, write_buffer)
                        return
                    except OSError:
                        pass        # for example a read-only folder with a writable file: write in place, as before
                with open(self._filename, mode='w', encoding='utf-8') as overwrite:
                    tmp.seek(0)
                    shutil.copyfileobj(tmp, overwrite)

def slugify(value, allow_unicode=False):
    '''
    The below block comment applies to this function in it's entirety (including the header except for the BSD License text itself and this comment )
    '''
    '''
    Copyright (c) Django Software Foundation and individual contributors.
    All rights reserved.

    Redistribution and use in source and binary forms, with or without modification,
    are permitted provided that the following conditions are met:

        1. Redistributions of source code must retain the above copyright notice,
           this list of conditions and the following disclaimer.

        2. Redistributions in binary form must reproduce the above copyright
           notice, this list of conditions and the following disclaimer in the
           documentation and/or other materials provided with the distribution.

        3. Neither the name of Django nor the names of its contributors may be used
           to endorse or promote products derived from this software without
           specific prior written permission.

    THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND
    ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED
    WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
    DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT OWNER OR CONTRIBUTORS BE LIABLE FOR
    ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES
    (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES;
    LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON
    ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
    (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
    SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
    '''
    """
    Convert to ASCII if 'allow_unicode' is False. Convert spaces or repeated
    dashes to single dashes. Remove characters that aren't alphanumerics,
    underscores, or hyphens. Convert to lowercase. Also strip leading and
    trailing whitespace, dashes, and underscores.
    """
    value = str(value)
    if allow_unicode:
        value = unicodedata.normalize("NFKC", value)
    else:
        value = (
            unicodedata.normalize("NFKD", value)
            .encode("ascii", "ignore")
            .decode("ascii")
        )
    value = re.sub(r"[^\w\s-]", "", value.lower())
    return re.sub(r"[-\s]+", "-", value).strip("-_")


def path_preserving_split_ext(path):
    # Refactoring (fix): os.path.splitext returns an empty extension for names without one
    # (the old rsplit code raised IndexError, e.g. when moving an orphaned "README" onto an
    # existing "README") and does not treat a leading dot as an extension (".hidden" used to
    # become "(1).hidden" on a clash, now ".hidden(1)"). Results are unchanged for "name.ext".
    root, extension = os.path.splitext(os.path.basename(path))
    return [os.path.join(os.path.dirname(path), root), extension]

MAX_CLASH_COUNT = 1000          # numbered names "(1)" ... "(1000)" that move_with_increment_on_clash tries before it gives up

def move_with_increment_on_clash(src,dst,count=0):
    """Move `src` to `dst`; if a file is there, to the first free numbered name: setup.exe -> setup(1).exe, setup(2).exe, ...
    (an existing folder receives `src` inside it, as shutil.move does). Entry 0.5.101: a loop, not a recursion (every taken name used to add
    a stack frame, and after about 1000 the move died with a RecursionError, which is no OSError: the callers that catch OSError did not catch it),
    and when MAX_CLASH_COUNT numbered names are taken it raises FileExistsError, which they do."""
    while True:
        if (count == 0):
            potDst = dst
        else:
            if os.path.isdir(dst):
                potDst =  dst + "(" +str(count) + ")"
            else:
                root,ext = path_preserving_split_ext(dst)
                potDst = numbered_name(root, ext, count)
            warn('Unresolved destination clash for "{}" detected. Trying "{}"'.format(dst,potDst))
        if (not os.path.exists(potDst)) or (os.path.isdir(potDst)):
            shutil.move(src,potDst)
            return
        count += 1
        if count > MAX_CLASH_COUNT:
            raise FileExistsError(errno.EEXIST, "no free name found among %d numbered alternatives" % MAX_CLASH_COUNT, dst)

def _attrdict_tree(value):
    """Recursively restore AttrDict access for data loaded from a literal structure."""
    if isinstance(value, dict):
        result = AttrDict()
        for key, item in value.items():
            result[key] = _attrdict_tree(item)
        return result
    if isinstance(value, list):
        return [_attrdict_tree(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_attrdict_tree(item) for item in value)
    return value


def _load_legacy_literal(text):
    """Safely load historical pprint/AttrDict data without executing Python code."""
    # Remove only the known AttrDict(**{...}) wrapper tokens. A plain text replacement of
    # the closing ``})`` would corrupt legitimate string values containing those characters.
    tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
    remove = set()
    for i in range(len(tokens) - 3):
        if (tokens[i].type == tokenize.NAME and tokens[i].string == 'AttrDict'
                and tokens[i + 1].string == '(' and tokens[i + 2].string == '**'
                and tokens[i + 3].string == '{'):
            depth = 0
            for j in range(i + 3, len(tokens)):
                if tokens[j].type == tokenize.OP and tokens[j].string == '{':
                    depth += 1
                elif tokens[j].type == tokenize.OP and tokens[j].string == '}':
                    depth -= 1
                    if depth == 0:
                        if j + 1 < len(tokens) and tokens[j + 1].string == ')':
                            remove.update((i, i + 1, i + 2, j + 1))
                        break
    literal_text = tokenize.untokenize([token for i, token in enumerate(tokens) if i not in remove])
    # Python 3.10 and newer ignore spaces and tabs before the expression; 3.8 and 3.9 raise IndentationError for them, and the removed
    # `AttrDict(**` leaves exactly such spaces.
    return _attrdict_tree(ast.literal_eval(literal_text.strip()))


def parse_manifest_text(ad, filepath, save_repair=True):
    """Items from the text of a manifest file (JSON or old format). Raises ManifestDamaged if it cannot be read."""
    json_items = manifest_from_json(ad)
    if json_items is not None:
        return json_items

    compiledregexclose = re.compile(r"'changelog':.*?(?:'downloads':|'changelog_end':)|'Report-To':.*?'Server':|'report-to':.*?'server':|(})",re.DOTALL)
    compiledregexopen =  re.compile(r"'changelog':.*?(?:'downloads':|'changelog_end':)|'Report-To':.*?'Server':|'report-to':.*?'server':|({)",re.DOTALL)
    #compiledregexmungeopen = re.compile(r"((?:AttrDict\(**)+{")
    #compiledregexmungeclose = re.compile(r"}\)+")
    compiledregexmunge = re.compile(r"((?:AttrDict\(\*\*)+{)(.*?)(}\)+)")

    def myreplacementopen(m):
        if m.group(1):
           return "AttrDict(**{"
        else:
           return m.group(0)
    def myreplacementclose(m):
        if m.group(1):
            return "})"
        else:
            return m.group(0)
    def mungereplacement(m):
        return "{" + m.group(2) + "}"

    mungeDetected = compiledregexmunge.search(ad)
    if mungeDetected:
        warn("detected AttrDict error in manifest")
        while(compiledregexmunge.search(ad)):
            ad = compiledregexmunge.sub(mungereplacement,ad)
        warn("fixed AttrDict in manifest. If this occurs more than once please report it to the maintainer.")

    ad =  compiledregexopen.sub(myreplacementopen,ad)
    ad =  compiledregexclose.sub(myreplacementclose,ad)

    ad = re.sub(r"'size': ([0-9]+)L,",r"'size': \1,",ad)
    try:
        db = _load_legacy_literal(ad)
    except Exception as e:
        raise ManifestDamaged("%s: %s" % (type(e).__name__, e))
    if not isinstance(db, list):
        raise ManifestDamaged("the old-format data is of type %s, not a list of games" % type(db).__name__)
    if not all(isinstance(game, dict) for game in db):
        raise ManifestDamaged("the old-format list holds entries that are not games")
    if (mungeDetected and save_repair):
        try:
            save_manifest(db,filepath)
        except IOError:
            error("Could not save repaired manifest, aborting")
            raise SystemExit(1)
    return db


def _windows_console_input(fd):
    """True if the file descriptor is a real Windows console (someone can type into it).
    isatty() is not enough on Windows: it also says yes for the NUL device, which is what a scheduled task or
    'command < NUL' gives as input. Only a real console has a console mode."""
    import ctypes, msvcrt
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel32.GetConsoleMode.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.GetConsoleMode.restype = wintypes.BOOL
    mode = wintypes.DWORD()
    return bool(kernel32.GetConsoleMode(msvcrt.get_osfhandle(fd), ctypes.byref(mode)))


def _stdin_is_interactive():
    """True if a person can answer a question on this run's standard input."""
    try:
        if sys.stdin is None or not sys.stdin.isatty():
            return False
        if os.name == 'nt':
            return _windows_console_input(sys.stdin.fileno())
        return True
    except Exception:
        return False


# -usebackup: a missing or damaged manifest is replaced by its backup copy without asking, for runs that cannot ask (scheduled tasks)
MANIFEST_USE_BACKUP = False


def ask_yes_no(question):
    """Ask on the terminal; the default (just Enter) is no."""
    try:
        answer = input(question + " [y/N] ")
    except EOFError:
        return False
    return answer.strip().lower() in ('y', 'yes', 'j', 'ja')


def _keep_copy(source, kept):
    """Copy `source` to the file name `kept` (with a time stamp added if that name is taken). Returns the name of the copy.
    The copy is made with _copy_file_atomically (0.5.97): `kept` is either missing or complete, never cut off."""
    if os.path.exists(kept):
        kept += datetime.datetime.now().strftime('.%Y%m%d-%H%M%S')
    _copy_file_atomically(source, kept)
    return kept


def _manual_recovery_instructions(filepath, has_backup):
    """What to do by hand; only shown once the program has stopped (every question was declined, or nobody could be asked)."""
    backup = filepath + BACKUP_EXT
    if has_backup:
        error("To use the backup yourself: copy '%s' over '%s'." % (backup, filepath))
    error("To start from scratch yourself: delete or move '%s'%s, then run 'update' to build a new manifest."
          % (filepath, (" and '%s'" % backup) if has_backup else ""))


def _restore_manifest_from_backup(filepath, backup):
    """Check the backup, keep a damaged manifest as <file>.damaged, copy the backup over the manifest and return its items."""
    try:                                                    # make sure the backup is usable before anything is replaced
        with open(backup, mode='r', encoding='utf-8') as r:
            items = parse_manifest_text(r.read(), filepath, save_repair=False)
    except ManifestTooNew as e:
        _stop_for_newer_manifest(backup, e.version, 'backup copy')
    except (OSError, UnicodeDecodeError, ManifestDamaged) as e:
        error("The backup copy is not usable either (%s). Nothing was changed." % e)
        raise SystemExit(1)
    if os.path.exists(filepath):                            # never throw the damaged file away
        info("the damaged file was kept as '%s'" % _keep_copy(filepath, filepath + '.damaged'))
    _copy_file_atomically(backup, filepath)                 # not onto the fixed name <file>.tmp, and never a half copy
    info("restored '%s' from '%s'" % (filepath, backup))
    return items


def recover_manifest(filepath, problem):
    """`filepath` is missing or damaged. Say what is wrong, then ask:
    1. if a backup copy exists (<file>.bak, the manifest as it was before the last save): use it?
    2. if not: start a new, empty manifest? (only for 'update', the command that builds the manifest; for any other command an
       empty manifest is useless or dangerous, e.g. 'clean' would treat every game folder as an orphan)
    Returns the items to work with. If both questions are declined, or nobody can be asked (scheduled run), the program stops
    with exit status 1 and only then explains how to restore or start over by hand."""
    backup = filepath + BACKUP_EXT
    has_backup = os.path.exists(backup)
    error("The manifest file '%s' %s." % (filepath, problem))
    if has_backup:
        try:
            stat = os.stat(backup)
            details = " (last changed %s, %s)" % (datetime.datetime.fromtimestamp(stat.st_mtime).strftime('%Y-%m-%d %H:%M'), pretty_size(stat.st_size))
        except OSError:
            details = ""
        error("A backup copy exists: '%s'%s. It is the manifest as it was before the last save." % (backup, details))
    else:
        error("There is no backup copy ('%s') to fall back on." % backup)
    if has_backup and MANIFEST_USE_BACKUP:
        warn("-usebackup was given: using the backup copy '%s' without asking." % backup)
        items = _restore_manifest_from_backup(filepath, backup)           # stops, changing nothing, if the backup is not usable either
        run_report.count('manifests restored from the backup copy')
        return items
    if not _stdin_is_interactive():
        error("Not asking, because this run is not interactive (run it again in a terminal to be asked, or add -usebackup to use the backup copy "
              "without asking).")
        _manual_recovery_instructions(filepath, has_backup)
        raise SystemExit(1)
    if has_backup and ask_yes_no("Use the backup copy '%s' instead?" % backup):
        return _restore_manifest_from_backup(filepath, backup)
    command = run_report.command
    if command not in (None, 'update'):
        error("'%s' needs an existing manifest; only 'update' can build a new one." % command)
        _manual_recovery_instructions(filepath, has_backup)
        raise SystemExit(1)
    warn("A new manifest starts empty, so the next update has to fetch every game again (this takes a while for a large library).")
    if not ask_yes_no("Start a new, empty manifest '%s' instead?" % filepath):
        error("Not starting a new manifest either, stopping.")
        _manual_recovery_instructions(filepath, has_backup)
        raise SystemExit(1)
    if os.path.exists(filepath):                            # never throw anything away
        info("the damaged file was kept as '%s'" % _keep_copy(filepath, filepath + '.damaged'))
    if has_backup:                                          # a later save would overwrite the backup
        info("the old backup was kept as '%s'" % _keep_copy(backup, filepath + '.oldbackup'))
    info("starting a new manifest '%s'" % filepath)
    return []


def load_manifest(filepath=MANIFEST_FILENAME, require_existing=False):
    """The items of the manifest. With require_existing (download, verify, import, backup, list, export, diagnostics: commands that are useless
    without a manifest) a manifest that does not exist, and has no backup, stops the program; without it that is the first run and the result is an
    empty list (update, which builds the manifest; clean, which has its own refusal; wishlist, which only marks the games you own)."""
    info('loading local manifest...')
    try:
        with open(filepath, mode='r', encoding='utf-8') as r:
            ad = r.read()
    except FileNotFoundError:
        if os.path.exists(filepath + BACKUP_EXT):
            return recover_manifest(filepath, "was not found")
        if require_existing:
            # Not the first run: only `update` builds the manifest. Most often the program was started in the wrong folder (the manifest is read
            # from the current folder), and without this a scheduled run would end with exit status 0 after doing nothing.
            error("The manifest '%s' does not exist (the manifest is read from the current folder, '%s'), and there is no backup copy. '%s' needs "
                  "it, so nothing was done. Run it from the folder that holds the manifest, or run 'update' first to make one."
                  % (os.path.abspath(filepath), os.getcwd(), run_report.command or 'this command'))
            raise SystemExit(1)
        return []                                           # no manifest and no backup: the first run
    except UnicodeDecodeError as e:
        return recover_manifest(filepath, "is damaged (%s)" % e)
    except OSError as e:                                    # e.g. no permission, or locked by another program
        error("The manifest file '%s' cannot be read (%s). Stopping, so that it is not mistaken for an empty library." % (filepath, e))
        raise SystemExit(1)
    try:
        return parse_manifest_text(ad, filepath)
    except ManifestTooNew as e:
        _stop_for_newer_manifest(filepath, e.version)
    except ManifestDamaged as e:
        return recover_manifest(filepath, "is damaged (%s)" % e)


def save_manifest(items,filepath=MANIFEST_FILENAME,update_md5_xml=False,delete_md5_xml=False):
    if update_md5_xml:
        #existing_md5s = []
        all_items_by_title = {}
        # make convenient dict with title/dirname as key
        for item in items:
            try:
                _ = item.folder_name
            except AttributeError:
                item.folder_name = item.title
            all_items_by_title[item.folder_name] = item

        if os.path.isdir(MD5_DIR_NAME):
            info ("Cleaning up " + MD5_DIR_NAME)
            for cur_dir in sorted(os.listdir(MD5_DIR_NAME)):
                cur_fulldir = os.path.join(MD5_DIR_NAME, cur_dir)
                if os.path.isdir(cur_fulldir):
                    if cur_dir not in all_items_by_title:
                        #ToDo: Maybe try to rename ? Content file names will probably change when renamed (and can't be recognised by md5s as partial downloads) so maybe not wortwhile ?
                        info("Removing outdated directory " + cur_fulldir)
                        shutil.rmtree(cur_fulldir)
                    else:
                        # dir is valid game folder, check its files
                        expected_dirnames = []
                        expected_dirnames.append("downloads")
                        expected_dirnames.append("extras")
                        for cur_dir_file in os.listdir(cur_fulldir):
                            if os.path.isdir(os.path.join(MD5_DIR_NAME, cur_dir, cur_dir_file)):
                                if cur_dir_file not in expected_dirnames:
                                    info("Removing incorrect subdirectory " + os.path.join(MD5_DIR_NAME, cur_dir, cur_dir_file))
                                    shutil.rmtree(os.path.join(MD5_DIR_NAME, cur_dir, cur_dir_file))
                                else:
                                    cur_fulldir2 = os.path.join(MD5_DIR_NAME, cur_dir,cur_dir_file)
                                    if cur_dir_file == "downloads":
                                        downloads = all_items_by_title[cur_dir].downloads
                                        # An unknown OS or language can be the result of an incomplete GOG
                                        # response. Absence from the current list is not proof that the
                                        # corresponding MD5 directory is obsolete.
                                        has_unknown_os = any(not game_item.os_type for game_item in downloads)
                                        os_types = {game_item.os_type for game_item in downloads if game_item.os_type}
                                        for os_entry in os.listdir(cur_fulldir2):
                                            os_path = os.path.join(cur_fulldir2, os_entry)
                                            if not os.path.isdir(os_path):
                                                info("Removing invalid file " + os_path)
                                                os.remove(os_path)
                                                continue
                                            if not has_unknown_os and os_entry not in os_types:
                                                info("Removing incorrect subdirectory " + os_path)
                                                shutil.rmtree(os_path)
                                                continue
                                            # If an OS is unknown, its MD5 data could be in any OS
                                            # directory. Preserve the whole downloads tree rather than
                                            # making guesses about which existing directory it belongs to.
                                            if has_unknown_os:
                                                continue

                                            os_game_items = [x for x in downloads if x.os_type == os_entry]
                                            has_unknown_lang = any(not game_item.lang for game_item in os_game_items)
                                            langs = {game_item.lang for game_item in os_game_items if game_item.lang}
                                            for lang_entry in os.listdir(os_path):
                                                lang_path = os.path.join(os_path, lang_entry)
                                                if not os.path.isdir(lang_path):
                                                    info("Removing invalid file " + lang_path)
                                                    os.remove(lang_path)
                                                    continue
                                                if not has_unknown_lang and lang_entry not in langs:
                                                    info("Removing incorrect subdirectory " + lang_path)
                                                    shutil.rmtree(lang_path)
                                                    continue
                                                # A missing language can belong to any existing language
                                                # directory under this OS. Do not prune files or folders.
                                                if has_unknown_lang:
                                                    continue

                                                lang_items = [x for x in os_game_items if x.lang == lang_entry]
                                                expected_filenames = []
                                                has_unknown_filename = False
                                                for game_item in lang_items:
                                                    if game_item.name is None:
                                                        has_unknown_filename = True
                                                        warn("Game item has OS and Lang but no name in game associated with " + lang_path)
                                                        if game_item.provisional_name:
                                                            warn("This was due to a failure to fetch file info: the provisional name of item was: " + game_item.provisional_name + " from " + game_item.manualUrl)
                                                    else:
                                                        expected_filenames.append(game_item.name + ".xml")

                                                for entry_name in os.listdir(lang_path):
                                                    entry_path = os.path.join(lang_path, entry_name)
                                                    if os.path.isdir(entry_path):
                                                        if not has_unknown_filename:
                                                            info("Removing subdirectory(?!) " + entry_path)
                                                            shutil.rmtree(entry_path) # There shouldn't be subdirectories here.
                                                    elif not has_unknown_filename and entry_name not in expected_filenames:
                                                        info("Removing outdated file " + entry_path)
                                                        os.remove(entry_path)
                                    elif cur_dir_file== "extras":
                                        expected_filenames = []
                                        has_unknown_filename = False
                                        for extra_item in all_items_by_title[cur_dir].extras:
                                            if extra_item.name is None:
                                                if not extra_item.unreleased:
                                                    has_unknown_filename = True
                                                    warn("Extra item that is probably released but has no name in extra associated with " + cur_fulldir2)
                                                    if extra_item.provisional_name:
                                                        warn("This was probably due to a failure to fetch file info: the provisional name of item was: " + extra_item.provisional_name + " from " + extra_item.manualUrl)
                                            else:
                                                expected_filenames.append(extra_item.name + ".xml")

                                        for cur_dir_file in os.listdir(cur_fulldir2):
                                            if os.path.isdir(os.path.join(cur_fulldir2, cur_dir_file)):
                                                info("Removing subdirectory(?!) " + os.path.join(cur_fulldir2, cur_dir_file))
                                                shutil.rmtree(os.path.join(cur_fulldir2, cur_dir_file)) #There shouldn't be subdirectories here ?? Nuke to keep clean.
                                            else:
                                                if not has_unknown_filename and cur_dir_file not in expected_filenames:
                                                    info("Removing outdated file " + os.path.join(cur_fulldir2, cur_dir_file))
                                                    os.remove(os.path.join(cur_fulldir2, cur_dir_file))
                            else:
                                info("Removing invalid file " + os.path.join(MD5_DIR_NAME, cur_dir, cur_dir_file))
                                os.remove(os.path.join(MD5_DIR_NAME,cur_dir, cur_dir_file))

    if update_md5_xml or delete_md5_xml:
        if not os.path.isdir(MD5_DIR_NAME):
            os.makedirs(MD5_DIR_NAME)
        for item in items:
            try:
                _ = item.folder_name
            except Exception:
                item.folder_name = item.title
            if not _md5_xml_folder_ok(item.folder_name):
                continue
            info("Handling MD5 XML info for " + item.folder_name)
            fname = os.path.join(MD5_DIR_NAME,item.folder_name)
            if not os.path.isdir(fname):
                os.makedirs(fname)
            for download in item.downloads:
                # A missing OS/language means the metadata is incomplete. There is
                # no safe destination for this XML, and joining None into a path
                # would fail; leave existing MD5 data untouched instead.
                if not download.os_type or not download.lang:
                    continue
                if not (_md5_xml_folder_ok(download.os_type) and _md5_xml_folder_ok(download.lang)):
                    continue
                ffdir = os.path.join(fname,"downloads",download.os_type,download.lang)
                if not os.path.isdir(ffdir):
                    os.makedirs(ffdir)
                if (download.name is None):
                    try:
                        text = download.gog_data.md5_xml.text
                        if text is not None and text != "":
                            warn("Download item with MD5 XML Data but without a filename exists in manifest")
                            if download.provisional_name:
                                warn("It should not be possible to have XML Data without a filename but with a provisional name but since you do, the provisional name of item was: " +  download.provisional_name + " from " + download.manualUrl)
                    except AttributeError:
                        pass
                if (download.name is not None and _md5_xml_name_ok(download.name)):
                    ffname = os.path.join(ffdir,download.name + ".xml")
                    #rffname = os.path.join(".",ffname)
                    try:
                        text = download.gog_data.md5_xml.text
                        #existing_md5s.append(ffname)
                        if (update_md5_xml):
                            with ConditionalWriter(ffname) as fd_xml:
                                fd_xml.write(text)
                        if (delete_md5_xml):
                            del download.gog_data.md5_xml["text"]
                    except AttributeError:
                        pass
            for extra in item.extras:
                ffdir = os.path.join(fname,'extras')
                if not os.path.isdir(ffdir):
                    os.makedirs(ffdir)
                if (extra.name is None):
                    try:
                        text = extra.gog_data.md5_xml.text
                        if text is not None and text != "":
                            warn("Extra item with MD5 XML Data but without a filename exists in manifest")
                            if extra.provisional_name:
                                warn("It should not be possible to have XML Data without a filename but with a provisional name but since you do, the provisional name of item was: " +  extra.provisional_name + " from " + extra.manualUrl)
                    except AttributeError:
                        pass
                if (extra.name is not None and _md5_xml_name_ok(extra.name)):
                    ffname = os.path.join(ffdir,extra.name + ".xml")
                    #rffname = os.path.join(".",ffname)
                    try:
                        text = extra.gog_data.md5_xml.text
                        #existing_md5s.append(ffname)
                        if (update_md5_xml):
                            with ConditionalWriter(ffname) as fd_xml:
                                fd_xml.write(text)
                        if (delete_md5_xml):
                            del extra.gog_data.md5_xml["text"]
                    except AttributeError:
                        pass

 #all_md5s = glob.glob()   Can't recursive glob before 3.5 so have to do this the hardway

    save_manifest_core(items,filepath)

def _replace_file(src, dst, attempts=SETTING_VALUES['file_replace_attempts'], delay=SETTING_VALUES['file_replace_delay']):
    """os.replace with a short retry; on Windows the destination can be briefly
    locked by a virus scanner or indexer, which raises PermissionError."""
    for attempt in range(attempts):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(delay)

def _fsync_directory(path):
    """Best effort: make the rename itself durable. Not possible on Windows."""
    try:
        fd = os.open(os.path.dirname(os.path.abspath(path)), os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)

def _copy_file_atomically(source, destination):
    """Copy `source` to `destination` so that `destination` is always either what it was or the complete copy (Refactoring, 0.5.96).

    The copy is written to a unique temporary file in the folder of `destination` (a fixed name could be a leftover or a link that someone
    placed there), forced to disk, given the permissions of `source`, and then put in place with _replace_file. If anything fails, even
    Ctrl-C, the temporary file is removed and `destination` is untouched: a plain copy onto the file itself would leave it cut off, and the
    backup of the manifest is the file that is needed when the manifest is damaged."""
    directory = os.path.dirname(os.path.abspath(destination))
    with open(source, 'rb') as r:
        fd, tmp_path = tempfile.mkstemp(prefix=os.path.basename(destination) + '.', suffix=TEMP_EXT, dir=directory)
        try:
            os.close(fd)
            with open(tmp_path, 'wb') as w:
                shutil.copyfileobj(r, w)
                w.flush()
                os.fsync(w.fileno())
            try:
                shutil.copymode(source, tmp_path)
            except OSError:
                pass
            _replace_file(tmp_path, destination)
        except BaseException:
            try:
                os.remove(tmp_path)
            except OSError:
                pass
            raise
    _fsync_directory(destination)

def atomic_write_text(path, write_fn, backup_path=None, mode=None):
    """Atomically write UTF-8 text using a unique temporary file in the destination directory.

    A unique file avoids following a pre-created ``.tmp`` symlink and avoids collisions between
    unrelated writers. Existing destination permissions are preserved unless an explicit mode
    is supplied. ``mode`` is used for secrets such as the GOG token (0600 on POSIX).
    """
    directory = os.path.dirname(os.path.abspath(path))
    legacy_tmp = path + TEMP_EXT
    try:
        os.remove(legacy_tmp)
    except OSError:
        pass
    fd, tmp_path = tempfile.mkstemp(prefix=os.path.basename(path) + '.', suffix=TEMP_EXT, dir=directory)
    try:
        if mode is not None and os.name != 'nt':
            os.chmod(tmp_path, mode)
        w = os.fdopen(fd, mode='w', encoding='utf-8')
        fd = None                       # the file object owns the descriptor from here on, and closes it
        with w:
            write_fn(w)
            w.flush()
            os.fsync(w.fileno())
        if os.path.exists(path):
            if mode is None:
                try:
                    shutil.copymode(path, tmp_path)
                except OSError:
                    pass
            if backup_path is not None:
                _copy_file_atomically(path, backup_path)
        _replace_file(tmp_path, path)
    except BaseException:
        if fd is not None:              # only when no file object took the descriptor over (closing it again would close a
            try:                        # file that another thread opened in the meantime, which got the same number)
                os.close(fd)
            except OSError:
                pass
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        raise
    _fsync_directory(path)

# ---------------------------------------------------------------------------------------------
# Manifest file format
#
# Refactoring: the manifest used to be Python text (pprint) that had to be formatted and evaluated again, which took
# seconds on a large library (about 9 s per save and 8 s per load in one real log). It is now written as indented JSON:
# still plain text you can open in any editor (one field per line), but roughly 20x faster to save and 100x faster to
# load. The old format can always be read, and written on request (-manifestformat legacy), e.g. to keep using other
# gogrepo versions. Every JSON save is read back and compared with what was written; if anything would not survive
# exactly (tuples, non-text dict keys, NaN ...) that save uses the old format instead, so no data can be changed by it.
# ---------------------------------------------------------------------------------------------
MANIFEST_FORMAT = 'json'          # 'json' or 'legacy'; set from -manifestformat
MANIFEST_JSON_VERSION = 1
LEGACY_BACKUP_EXT = '.legacy'     # copy of a manifest in the old format, made before the first JSON save over it

def _attrdict_from_json_object(obj):
    """json.loads hook: every JSON object becomes an AttrDict (built with update, so any key name works)."""
    result = AttrDict()
    result.update(obj)
    return result

def manifest_to_json(items, game_count):
    """Text of the manifest as JSON, or None if that would not read back exactly the same."""
    try:
        text = json.dumps({'gogrepoc_manifest': MANIFEST_JSON_VERSION, 'games': game_count, 'items': items},
                          indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False)
        stored = json.loads(text, object_hook=_attrdict_from_json_object)['items']
    except (TypeError, ValueError, RecursionError) as e:
        warn("the manifest cannot be stored as JSON (%s), using the old format for this save" % e)
        return None
    if stored != items:
        warn("the manifest would not read back identically from JSON (tuples or non-text keys?), using the old format for this save")
        return None
    return text

class ManifestDamaged(Exception):
    """A manifest file whose content cannot be read."""


class ManifestTooNew(Exception):
    """A manifest in the JSON format whose format number is higher than this program reads (0.5.100). It is not damaged, so it must never be
    'recovered' (replaced by the backup or by a new manifest): the program stops and says that it needs to be updated. Not a ManifestDamaged."""
    def __init__(self, version):
        Exception.__init__(self, version)
        self.version = version


def manifest_from_json(text):
    """Items of a manifest in the JSON format; None if `text` is in the old format. Raises ManifestDamaged if the JSON is broken, and
    ManifestTooNew if its format number is higher than MANIFEST_JSON_VERSION.
    Only the envelope is checked (0.5.100), not the items: the format number (a whole number of 1 or more; a file without one is read as format 1)
    and `games` (a count, when present; it is NOT compared with the number of items, because the resume file holds one item more, its properties
    record). The format number is checked first: a newer format may change anything else."""
    if text.lstrip()[:1] != '{':          # the JSON format starts with '{', the old one with '#' or '['
        return None
    try:
        data = json.loads(text, object_hook=_attrdict_from_json_object)
        if 'gogrepoc_manifest' in data:
            version = data['gogrepoc_manifest']
            if isinstance(version, bool) or not isinstance(version, int):
                raise ValueError("the format number 'gogrepoc_manifest' is not a whole number")
            if version < 1:
                raise ValueError("the format number 'gogrepoc_manifest' is below 1")
            if version > MANIFEST_JSON_VERSION:
                raise ManifestTooNew(version)
        if 'games' in data:
            games = data['games']
            if isinstance(games, bool) or not isinstance(games, int) or games < 0:
                raise ValueError("'games' is not a count")
        items = data['items']
        if not isinstance(items, list):
            raise ValueError("'items' is not a list")
    except (ValueError, KeyError, TypeError) as e:
        raise ManifestDamaged(str(e))
    return items


def _newer_format_text(version):
    return "was written in a newer format (%d; this program, version %s, reads formats up to %d), most likely by a newer version of this program" % (
        version, __version__, MANIFEST_JSON_VERSION)


def _stop_for_newer_manifest(filepath, version, what='manifest file'):
    """The manifest (or its backup copy) is in a format that this program does not know: say so and stop (exit status 1). Nothing is changed,
    and neither the backup copy nor a new manifest is offered: the file is not damaged."""
    error("The %s '%s' %s. Update this program to go on. Nothing was changed: the manifest and its backup copy were not touched, no backup copy was "
          "restored and no new manifest was started." % (what, filepath, _newer_format_text(version)))
    raise SystemExit(1)

def keep_legacy_copy(filepath):
    """Before the first JSON save over a manifest in the old format: keep that file as <file>.legacy, once.
    Returns False if the copy could not be made (then the caller must not switch the format)."""
    legacy_copy = filepath + LEGACY_BACKUP_EXT
    try:
        if os.path.exists(legacy_copy) or not os.path.exists(filepath):
            return True
        with open(filepath, encoding='utf-8') as f:
            first = f.read(64).lstrip()[:1]
        if first in ('#', '['):
            _copy_file_atomically(filepath, legacy_copy)      # complete or missing: a cut-off .legacy would count as "kept once" at the next save
            info("the manifest is now saved in the faster JSON format; the old-format file was kept as %s" % legacy_copy)
    except (OSError, UnicodeDecodeError) as e:
        warn("could not keep a copy of the old-format manifest (%s), not switching to the JSON format" % e)
        return False
    return True

def save_manifest_core_worker(items,filepath,hasManifestPropsItem=False):
    len_adjustment = -1 if hasManifestPropsItem else 0
    game_count = len(items)+len_adjustment
    json_text = manifest_to_json(items, game_count) if MANIFEST_FORMAT == 'json' else None
    if json_text is not None and not keep_legacy_copy(filepath):
        json_text = None
    def write(w):
        if json_text is not None:
            w.write(json_text)
        else:
            print('# {} games'.format(game_count), file=w)
            pprint.pprint(items, width=123, stream=w)
    atomic_write_text(filepath, write, backup_path=filepath+BACKUP_EXT)


def save_manifest_core(items,filepath=MANIFEST_FILENAME):
    info('saving manifest...')
    save_manifest_core_worker(items,filepath)
    info('saved manifest')



def save_resume_manifest(items):
    info('saving resume manifest...')
    save_manifest_core_worker(items,RESUME_MANIFEST_FILENAME,True)
    info('saved resume manifest')

def _stop_for_resume_file(filepath, problem, cannot_read=False):
    """The resume file exists but cannot be used: say so and stop (exit status 1). It only remembers which games of an unfinished update are
    still to be fetched, so nothing is lost but time, but it must never silently turn into a fresh update."""
    advice = ("To go on, delete the file: the next update then starts without it." if not cannot_read else
              "Check the file and its permissions, and whether another program uses it. Deleting it also lets the update go on (it then starts without it).")
    if os.path.exists(filepath + BACKUP_EXT):
        advice += " Or copy %s over it." % (filepath + BACKUP_EXT)
    error("The resume file '%s' %s. It only remembers which games of an unfinished update are still to be fetched. Nothing was changed, and the run "
          "stops here so that it is not mistaken for 'nothing to resume'. %s" % (filepath, problem, advice))
    raise SystemExit(1)

def load_resume_manifest(filepath=RESUME_MANIFEST_FILENAME):
    """The items of the resume file: the games and, last, the properties record. [] if there is no file. A file that exists but cannot be read
    or understood stops the program with a message (it is never taken for 'no file')."""
    info('loading local resume manifest...')
    try:
        with open(filepath, mode='r', encoding='utf-8') as r:
            text = r.read()
    except FileNotFoundError:
        return []
    except (OSError, UnicodeDecodeError) as e:
        _stop_for_resume_file(filepath, "cannot be read (%s)" % e, cannot_read=True)
    try:
        items = manifest_from_json(text)
        if items is None:                   # the old format: Python literals, read without running anything. The text is not changed first (a text
                                            # replacement of '{' and '}' would also change braces inside titles and changelogs)
            items = _load_legacy_literal(re.sub(r"'size': ([0-9]+)L,", r"'size': \1,", text))
    except ManifestTooNew as e:
        _stop_for_resume_file(filepath, _newer_format_text(e.version))
    except ManifestDamaged as e:
        _stop_for_resume_file(filepath, "is damaged (%s)" % e)
    except Exception as e:                  # a damaged old-format file can raise any of several errors
        _stop_for_resume_file(filepath, "is damaged (%s: %s)" % (type(e).__name__, e))
    if not isinstance(items, list) or not items:
        _stop_for_resume_file(filepath, "is damaged (it holds no list of games and properties)")
    return items

def check_resume_manifest(items, filepath=RESUME_MANIFEST_FILENAME):
    """The properties record of the resume file's items (the last one, as load_resume_manifest returns them), after a check of what update relies on.
    Anything that does not fit stops the program with a message: a damaged resume file is never taken for 'nothing to resume'."""
    props = items[-1]
    if not isinstance(props, dict):
        _stop_for_resume_file(filepath, "is damaged (its last entry is not the properties record)")
    if not all(isinstance(item, dict) for item in items[:-1]):
        _stop_for_resume_file(filepath, "is damaged (an entry for a game is not a record)")
    counts = props.get('failure_counts')
    if counts is not None and not (isinstance(counts, dict) and all(isinstance(k, str) and isinstance(v, int) and not isinstance(v, bool) and v >= 0
                                                                      for k, v in counts.items())):
        _stop_for_resume_file(filepath, "is damaged ('failure_counts' is not a table of game ids and counts)")
    if 'complete' in props and not isinstance(props['complete'], bool):
        _stop_for_resume_file(filepath, "is damaged ('complete' is neither yes nor no)")
    if props.get('resume_manifest_syntax_version', -1) == RESUME_MANIFEST_SYNTAX_VERSION:
        if 'complete' not in props:
            _stop_for_resume_file(filepath, "is damaged ('complete' is missing)")
        if not props['complete']:
            # a file of this version that is not complete is going to be resumed: what that needs must be there, and of the right kind
            for key, kind in (('os_list', list), ('lang_list', list), ('installers', str), ('strict', bool)):
                if not isinstance(props.get(key), kind):
                    _stop_for_resume_file(filepath, "is damaged ('%s' is missing or of the wrong kind)" % key)
    return props

def open_notrunc(name, bufsize=4*1024):
    flags = os.O_WRONLY | os.O_CREAT
    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY  # windows
    fd = os.open(name, flags, 0o666)
    return os.fdopen(fd, 'wb', bufsize)

def open_notruncwrrd(name, bufsize=4*1024):
    flags = os.O_RDWR | os.O_CREAT
    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY  # windows
    fd = os.open(name, flags, 0o666)
    return os.fdopen(fd, 'r+b', bufsize)


def hashstream(stream,start,end):
    stream.seek(start)
    readlength = (end - start)+1
    hasher = hashlib.md5()
    try:
        buf = stream.read(readlength)
        hasher.update(buf)
    except Exception:
        log_exception('')
        raise
    return hasher.hexdigest()

def hashfile(afile, blocksize=65536):
    # Refactoring (fix): the file is closed now (it used to be left to the garbage collector).
    hasher = hashlib.md5()
    with open(afile, 'rb') as f:
        buf = f.read(blocksize)
        while len(buf) > 0:
            hasher.update(buf)
            buf = f.read(blocksize)
    return hasher.hexdigest()


HASH_BLOCKSIZE = 1024 * 1024


def blake3_available():
    """True when the optional blake3 package is installed (entry 38)."""
    return _blake3 is not None


def _new_blake3_hasher():
    """A BLAKE3 hasher that may use several threads for large updates (when this version of the package can)."""
    try:
        return _blake3.blake3(max_threads=_blake3.blake3.AUTO)
    except (AttributeError, TypeError):
        return _blake3.blake3()


def hash_file(path, md5=True, blake3=False, blocksize=HASH_BLOCKSIZE):
    """Hashes a file with MD5 and/or BLAKE3 in ONE read pass. Returns {'md5': hex or None, 'blake3': hex or None}.
    When only BLAKE3 is wanted, the file is memory-mapped (fast, multi-threaded) if the package supports it; any problem
    with that falls back to normal reads. Entry 38."""
    result = {'md5': None, 'blake3': None}
    if blake3 and _blake3 is None:
        raise RuntimeError('the blake3 package is not installed')
    if blake3 and not md5:
        hasher = _new_blake3_hasher()
        update_mmap = getattr(hasher, 'update_mmap', None)
        if update_mmap is not None:
            try:
                update_mmap(path)
                result['blake3'] = hasher.hexdigest()
                return result
            except Exception:
                pass    # empty or unmappable file, or an older package: read it normally below
    md5_hasher = hashlib.md5() if md5 else None
    blake3_hasher = _new_blake3_hasher() if blake3 else None
    buf = bytearray(blocksize)
    view = memoryview(buf)
    with open(path, 'rb', buffering=0) as f:
        while True:
            n = f.readinto(buf)
            if not n:
                break
            chunk = view[:n]
            if md5_hasher is not None:
                md5_hasher.update(chunk)
            if blake3_hasher is not None:
                blake3_hasher.update(chunk)
    if md5_hasher is not None:
        result['md5'] = md5_hasher.hexdigest()
    if blake3_hasher is not None:
        result['blake3'] = blake3_hasher.hexdigest()
    return result


def test_zipfile(filename):
    """Opens filename and tests the file for ZIP integrity.  Returns True if
    zipfile passes the integrity test, False otherwise.
    """
    badZipException = zipfile.BadZipFile

    try:
        with zipfile.ZipFile(filename, 'r') as f:
            if f.testzip() is None:
                return True
    except (badZipException,zlib.error) as e:
        return False
    return False


def pretty_size(n):
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if n < 1024 or unit == 'TB':
            break
        n = n / 1024  # start at KB

    if unit == 'B':
        return "{0}{1}".format(n, unit)
    else:
        return "{0:.2f}{1}".format(n, unit)


def get_total_size(dir):
    total = 0
    for (root, dirnames, filenames) in os.walk(dir):
        for f in filenames:
            total += os.path.getsize(os.path.join(root, f))
    return total


def item_checkdb(search_id, gamesdb):
    for i in range(len(gamesdb)):
        if search_id == gamesdb[i].id:
            return i
    return None

def _rename_destination_matches_item(path, item):
    """Return True only when a destination is positively identified as this item.

    Missing size or MD5 is not evidence of a match. This conservative check is
    important when a destination name is reused by a circular rename.
    """
    expected_size = getattr(item, 'size', None)
    expected_md5 = getattr(item, 'md5', None)
    if expected_size is None or not expected_md5 or not os.path.isfile(path):
        return False
    try:
        return os.path.getsize(path) == expected_size and hashfile(path).lower() == str(expected_md5).lower()
    except OSError:
        return False


def _ensure_orphan_directory(savedir, game_folder):
    """Create the game's orphan directory only when a real move is required."""
    orphan_root = os.path.join(savedir, ORPHAN_DIR_NAME)
    orphan_dir = os.path.join(orphan_root, game_folder)
    os.makedirs(orphan_dir, exist_ok=True)
    return orphan_dir


def _rename_game_directories(savedir, gamesdb, dryrun):
    """Rename game folders as one staged group, so folder-name cycles are safe.

    All source directories are moved to a temporary sibling directory before
    any destination is touched. This supports swaps and longer cycles without
    orphaning another game's source directory as a destination clash.
    """
    import tempfile

    candidates = []
    for game in gamesdb:
        if not hasattr(game, 'old_title'):
            game.old_title = None
        if not hasattr(game, 'folder_name'):
            game.folder_name = game.title
        if not hasattr(game, 'old_folder_name'):
            game.old_folder_name = game.old_title
        old_name = game.old_folder_name
        new_name = game.folder_name
        if old_name is None or new_name is None or old_name == new_name:
            continue
        # Game folders are immediate children of savedir. Refuse path-like
        # metadata rather than allowing a rename to escape the library root.
        if (os.path.basename(old_name) != old_name or old_name in ('.', '..') or
                os.path.basename(new_name) != new_name or new_name in ('.', '..')):
            warn('    -> skipping unsafe game-folder rename "{}" -> "{}"'.format(old_name, new_name))
            continue
        src_dir = os.path.join(savedir, old_name)
        dst_dir = os.path.join(savedir, new_name)
        if os.path.isdir(src_dir):
            candidates.append((game, src_dir, dst_dir))

    if not candidates:
        return False

    source_counts = {}
    destination_counts = {}
    for _, src, dst in candidates:
        source_counts[src] = source_counts.get(src, 0) + 1
        destination_counts[dst] = destination_counts.get(dst, 0) + 1
    ambiguous = {path for path, count in source_counts.items() if count > 1}
    ambiguous.update(path for path, count in destination_counts.items() if count > 1)
    if ambiguous:
        for path in sorted(ambiguous):
            warn('    -> skipping ambiguous game-folder rename involving "{}"'.format(path))
        candidates = [(game, src, dst) for game, src, dst in candidates
                      if src not in ambiguous and dst not in ambiguous]
    if not candidates:
        return False

    if dryrun:
        for _, src, dst in candidates:
            info('  -> renaming directory "{}" -> "{}"'.format(src, dst))
        return False

    staging_root = tempfile.mkdtemp(prefix='.gogrepo-dir-rename-', dir=savedir)
    staged = []
    orphaned = []
    committed = []
    try:
        # Phase 1: free every source path before considering any destination.
        for index, (game, src, dst) in enumerate(candidates):
            staged_path = os.path.join(staging_root, str(index))
            try:
                shutil.move(src, staged_path)
                staged.append((game, src, dst, staged_path))
            except Exception:
                error('    -> game-directory staging failed "{}"'.format(src))
                for _, original, _, staged_path in reversed(staged):
                    if os.path.lexists(staged_path) and not os.path.lexists(original):
                        try:
                            shutil.move(staged_path, original)
                        except Exception:
                            error('    -> could not restore staged game directory; it remains at "{}"'.format(staged_path))
                return False

        # A destination that is another candidate's source is now free. Any
        # other existing destination is a genuine clash and is preserved in
        # the orphan area before the staged directory is installed.
        source_paths = {src for _, src, _ in candidates}
        for game, src, dst, staged_path in staged:
            if os.path.lexists(dst) and dst not in source_paths:
                warn("orphaning destination clash '{}'".format(dst))
                orphan_dir = _ensure_orphan_directory(savedir, game.folder_name)
                orphan_path = os.path.join(orphan_dir, game.folder_name)
                suffix = 1
                while os.path.lexists(orphan_path):
                    orphan_path = os.path.join(orphan_dir, '{}({})'.format(game.folder_name, suffix))
                    suffix += 1
                shutil.move(dst, orphan_path)
                orphaned.append((orphan_path, dst))

        # Phase 2: install every staged directory at its final name.
        for game, src, dst, staged_path in staged:
            if os.path.lexists(dst):
                raise OSError('destination still exists: {}'.format(dst))
            shutil.move(staged_path, dst)
            committed.append((game, src, dst, staged_path))
            info('  -> renaming directory "{}" -> "{}"'.format(src, dst))

        for game, _, _, _ in staged:
            game.old_folder_name = None
        return bool(staged)
    except Exception as exc:
        error('    -> game-directory rename group failed: {}'.format(exc))
        # Roll back installed destinations to their staging slots first, then
        # restore every source. Metadata remains pending for a later retry.
        for _, src, dst, staged_path in reversed(committed):
            if os.path.lexists(dst) and not os.path.lexists(staged_path):
                try:
                    shutil.move(dst, staged_path)
                except Exception:
                    error('    -> could not roll back game directory "{}"; it remains at "{}"'.format(dst, dst))
        for _, src, _, staged_path in reversed(staged):
            if os.path.lexists(staged_path) and not os.path.lexists(src):
                try:
                    shutil.move(staged_path, src)
                except Exception:
                    error('    -> could not restore game directory; it remains at "{}"'.format(staged_path))
        for orphan_path, original_path in reversed(orphaned):
            if os.path.lexists(orphan_path) and not os.path.lexists(original_path):
                try:
                    shutil.move(orphan_path, original_path)
                except Exception:
                    error('    -> could not restore destination clash; it remains at "{}"'.format(orphan_path))
        return False
    finally:
        try:
            os.rmdir(staging_root)
        except OSError:
            # Retain staged data if rollback itself could not restore it.
            pass


def handle_game_renames(savedir, gamesdb, dryrun, directory_gamesdb=None):
    """Apply pending game/file renames and report whether the manifest changed.

    Game directories and files are each staged as groups before their
    destinations are replaced, making swaps and longer rename cycles safe.
    """
    import tempfile

    info("scanning manifest for renames...")
    directory_gamesdb = gamesdb if directory_gamesdb is None else directory_gamesdb
    have_renamed = _rename_game_directories(savedir, directory_gamesdb, dryrun)

    for game in gamesdb:
        if not hasattr(game, 'galaxyDownloads'):
            game.galaxyDownloads = []
        if not hasattr(game, 'sharedDownloads'):
            game.sharedDownloads = []
        if not hasattr(game, 'folder_name'):
            game.folder_name = game.title
        if not hasattr(game, 'old_folder_name'):
            game.old_folder_name = getattr(game, 'old_title', None)
        game_dir = os.path.join(savedir, game.folder_name)
        all_game_files = (game.downloads + game.galaxyDownloads +
                          game.sharedDownloads + game.extras)
        pending = []
        for item in all_game_files:
            if not hasattr(item, 'old_name'):
                item.old_name = None
            if item.old_name is None or not getattr(item, 'name', None) or item.old_name == item.name:
                continue
            if path_escape_reason(item.old_name):
                # the old name is not a file of this folder, so there is nothing to move: forget the marker
                warn('    -> ignoring the rename from "{}": it is not the name of a file in the game folder'.format(_printable_name(item.old_name)))
                if not dryrun:
                    item.old_name = None
                    have_renamed = True
                continue
            unsafe = unsafe_file_name_reason(item.name)
            if unsafe:
                _report_refused_name(game.folder_name, item.name, unsafe)
                continue
            src_file = os.path.join(game_dir, item.old_name)
            dst_file = os.path.join(game_dir, item.name)
            pending.append((item, src_file, dst_file))

        if not pending:
            continue

        # A destination with a matching size AND MD5 is already the requested
        # file. Clear the stale rename marker, but never move that destination.
        satisfied_destinations = set()
        for item, src_file, dst_file in pending:
            if _rename_destination_matches_item(dst_file, item):
                satisfied_destinations.add(dst_file)
                if not dryrun:
                    item.old_name = None
                    have_renamed = True
                info('  -> destination already has the expected size and MD5: "{}"'.format(dst_file))

        # A path that is already a verified destination must not also be moved
        # as another item's source. Such ambiguous metadata is safer to leave
        # pending than to corrupt either file.
        candidates = []
        for item, src_file, dst_file in pending:
            if dst_file in satisfied_destinations:
                continue
            if src_file in satisfied_destinations:
                warn('    -> skipping ambiguous rename because its source is already a verified destination: "{}"'.format(src_file))
                continue
            if os.path.isfile(src_file):
                candidates.append((item, src_file, dst_file))
            elif _rename_destination_matches_item(dst_file, item):
                if not dryrun:
                    item.old_name = None
                    have_renamed = True
            # If neither source nor a positively verified destination exists,
            # keep old_name so the operation can be retried later.

        if not candidates:
            continue

        # Duplicate sources or destinations cannot be resolved unambiguously.
        source_counts = {}
        destination_counts = {}
        for _, src_file, dst_file in candidates:
            source_counts[src_file] = source_counts.get(src_file, 0) + 1
            destination_counts[dst_file] = destination_counts.get(dst_file, 0) + 1
        ambiguous = {path for path, count in source_counts.items() if count > 1}
        ambiguous.update(path for path, count in destination_counts.items() if count > 1)
        if ambiguous:
            for path in sorted(ambiguous):
                warn('    -> skipping ambiguous rename involving duplicate path "{}"'.format(path))
            candidates = [(item, src, dst) for item, src, dst in candidates
                          if src not in ambiguous and dst not in ambiguous]
        if not candidates:
            continue

        if dryrun:
            for _, src_file, dst_file in candidates:
                info('  -> renaming file "{}" -> "{}"'.format(src_file, dst_file))
            continue

        # Stage every source first. That frees all source paths before any
        # destination is touched, which is what makes rename cycles safe.
        staging_dir = tempfile.mkdtemp(prefix='.gogrepo-rename-', dir=game_dir)
        staged = []
        try:
            staging_failed = False
            for index, (item, src_file, dst_file) in enumerate(candidates):
                staged_file = os.path.join(staging_dir, str(index))
                try:
                    shutil.move(src_file, staged_file)
                    staged.append((item, src_file, dst_file, staged_file))
                except Exception:
                    error('    -> rename staging failed "{}"'.format(src_file))
                    item.prev_verified = False
                    have_renamed = True
                    staging_failed = True
                    break

            # Do not begin changing destinations unless every source in this
            # rename group was staged. Otherwise a failed source move could be
            # orphaned as another operation's destination.
            if staging_failed:
                for item, src_file, dst_file, staged_file in staged:
                    if os.path.exists(staged_file) and not os.path.exists(src_file):
                        try:
                            move_with_increment_on_clash(staged_file, src_file)
                        except Exception:
                            error('    -> could not restore staged file; it remains at "{}"'.format(staged_file))
                staged = []
            else:
                for item, src_file, dst_file, staged_file in staged:
                    try:
                        if os.path.exists(dst_file):
                            # A destination that was not another staged source is
                            # a genuine clash. Preserve it in !orphaned first.
                            warn("orphaning destination clash '{}'".format(dst_file))
                            orphan_dir = _ensure_orphan_directory(savedir, game.folder_name)
                            move_with_increment_on_clash(dst_file, os.path.join(orphan_dir, item.name))
                        info('  -> renaming file "{}" -> "{}"'.format(src_file, dst_file))
                        move_with_increment_on_clash(staged_file, dst_file)
                        item.old_name = None
                        have_renamed = True
                    except Exception:
                        error('    -> rename failed "{}" -> "{}"'.format(src_file, dst_file))
                        item.prev_verified = False
                        have_renamed = True
                        # Restore this file to its original name where possible.
                        if os.path.exists(staged_file) and not os.path.exists(src_file):
                            try:
                                move_with_increment_on_clash(staged_file, src_file)
                            except Exception:
                                error('    -> could not restore staged file; it remains at "{}"'.format(staged_file))

            # Roll back any sources that remain staged after a failed move.
            for item, src_file, dst_file, staged_file in staged:
                if os.path.exists(staged_file) and not os.path.exists(src_file):
                    try:
                        move_with_increment_on_clash(staged_file, src_file)
                    except Exception:
                        error('    -> could not restore staged file; it remains at "{}"'.format(staged_file))
        finally:
            try:
                os.rmdir(staging_dir)
            except OSError:
                # A file that could not be restored is deliberately left in
                # the staging directory and its path was logged above.
                pass

    return have_renamed


def _handle_game_renames_and_save(savedir, items, dryrun, manifest_items=None):
    """Run rename handling and persist changed state to the complete manifest."""
    changed = handle_game_renames(savedir, items, dryrun,
                                  directory_gamesdb=manifest_items)
    if changed and not dryrun:
        save_manifest(items if manifest_items is None else manifest_items)
    return changed


def handle_game_updates(olditem, newitem,strict, update_downloads_strict, update_extras_strict):
    try:
        _ = olditem.galaxyDownloads
    except AttributeError:
        olditem.galaxyDownloads = []

    try:
        a = olditem.sharedDownloads
    except AttributeError:
        olditem.sharedDownloads = []
    try:
        a = olditem.folder_name
    except AttributeError:
        olditem.folder_name = olditem.title
    try:
        a = newitem.folder_name
    except AttributeError:
        newitem.folder_name = newitem.title

    if newitem.has_updates:
        info('  -> gog flagged this game as updated')

    if olditem.title != newitem.title:
        info('  -> title has changed "{}" -> "{}"'.format(olditem.title, newitem.title))
        newitem.old_title = olditem.title

    if olditem.folder_name != newitem.folder_name:
        info('  -> folder name has changed "{}" -> "{}"'.format(olditem.folder_name, newitem.folder_name))
        newitem.old_folder_name = olditem.folder_name

    if olditem.long_title != newitem.long_title:
        try:
            info('  -> long title has change "{}" -> "{}"'.format(olditem.long_title, newitem.long_title))
        except UnicodeEncodeError:
            pass

    # Older gogrepoc manifests may not contain a changelog key.
    old_changelog = getattr(olditem, 'changelog', '')
    new_changelog = getattr(newitem, 'changelog', '')
    if old_changelog != new_changelog and new_changelog not in (None, ''):
        info('  -> changelog was updated')

    try:
        if olditem.serials != newitem.serials:
            info('  -> serial key(s) have changed')
    except AttributeError:
        if olditem.serial != '':
            info('  -> gogrepoc serial key format has changed')
        if olditem.serial != newitem.serial:
            info('  -> serial key has changed')

    #Done this way for backwards compatability. Would be faster to do each separately.
    for newDownload in newitem.downloads+newitem.galaxyDownloads+newitem.sharedDownloads:
        candidate = None
        for oldDownload in olditem.downloads+olditem.galaxyDownloads+olditem.sharedDownloads:
            if oldDownload.md5 is not None:
                if oldDownload.md5 == newDownload.md5 and oldDownload.size == newDownload.size and oldDownload.lang == newDownload.lang:
                    if oldDownload.name == newDownload.name:
                        candidate = oldDownload #Match already exists
                        break #Can't be overriden so end it now
                    if oldDownload.name != newDownload.name and ( candidate == None or candidate.md5 == None ) : #Will not override and gets overridden by a perfect match (also allows only one match)
                         candidate = oldDownload
            else:
                if oldDownload.size == newDownload.size and oldDownload.name == newDownload.name and oldDownload.lang == newDownload.lang and candidate == None:
                    candidate = AttrDict(**oldDownload.copy())
                    if strict:
                        candidate.blake3 = None    # entry 38: no md5 to confirm it is the same file, so the recorded BLAKE3 goes too
                        try:
                           candidate.prev_verified = False
                        except AttributeError:
                            pass
        if candidate != None:
            try:
                _ = candidate.unreleased
            except AttributeError:
                candidate.unreleased = False
            try:
                newDownload.prev_verified = candidate.prev_verified
            except AttributeError:
                newDownload.prev_verified = False
            newDownload.blake3 = getattr(candidate, 'blake3', None)    # entry 38: same content (md5/size/lang match), same BLAKE3
            try:
                newDownload.old_updated = candidate.old_updated #Propogate until actually updated.
            except AttributeError:
                newDownload.old_updated = None
            try:
                newDownload.force_change = candidate.force_change
            except AttributeError:
                newDownload.force_change = False #An entry lacking force_change will also lack old_updated so this gets handled later

            oldUpdateTime = None
            updateTime = None
            if newDownload.old_updated is not None:
                oldUpdateTime = datetime.datetime.fromisoformat(newDownload.old_updated)
            if newDownload.updated is not None:
                updateTime = datetime.datetime.fromisoformat(newDownload.updated)
            newestUpdateTime = None
            newer = False
            if updateTime is None:
                newer = True  #Treating this as definitive because it's probably a result of an item being removed
            elif oldUpdateTime is None:
                newestUpdateTime = newDownload.updated
            elif updateTime > oldUpdateTime:
                newer = True
                newestUpdateTime = newDownload.updated
            else:
                newestUpdateTime = newDownload.old_updated

            if candidate.name != newDownload.name:
                info('  -> in folder_name "{}" a download has changed name "{}" -> "{}"'.format(newitem.folder_name,candidate.name,newDownload.name))
                newDownload.old_name  = candidate.name
            if (candidate.md5 != None and candidate.md5 == newDownload.md5 and candidate.size == newDownload.size) or ( newDownload.unreleased and candidate.unreleased ):
                #Not released or MD5s match , so whatever the update was it doesn't matter
                newDownload.old_updated = newestUpdateTime
                newDownload.updated =  newestUpdateTime
            elif update_downloads_strict:
                newDownload.updated = newestUpdateTime #Don't forget our *newest* update time.
                if newer:
                    info('  -> in folder_name "{}" a download "{}" has probably been updated (update date {} -> {}) and has been marked for change."'.format(newitem.folder_name,newDownload.name,newDownload.old_updated,newDownload.updated))
                    newDownload.force_change = True
        else:
            #New file entry, presume changed
            newDownload.force_change = True

    for newExtra in newitem.extras:
        candidate = None
        for oldExtra in olditem.extras:
            if (oldExtra.md5 != None):
                if oldExtra.md5 == newExtra.md5 and oldExtra.size == newExtra.size:
                    if oldExtra.name == newExtra.name:
                        candidate = oldExtra #Match already exists
                        break #Can't be overriden so end it now
                    if oldExtra.name != newExtra.name and (candidate == None or candidate.md5 == None):
                        candidate = oldExtra
            else:
                if oldExtra.name == newExtra.name and oldExtra.size == newExtra.size and candidate == None:
                    candidate = AttrDict(**oldExtra.copy())
                    if strict:
                        candidate.blake3 = None    # entry 38
                        try:
                            #candidate.force_change = True
                            candidate.prev_verified = False
                        except AttributeError:
                            pass
        if candidate != None:
            try:
                _ = candidate.unreleased
            except AttributeError:
                candidate.unreleased = False
            try:
                newExtra.prev_verified = candidate.prev_verified
            except AttributeError:
                newExtra.prev_verified = False
            newExtra.blake3 = getattr(candidate, 'blake3', None)    # entry 38
            try:
                newExtra.force_change = candidate.force_change
            except AttributeError:
                newExtra.force_change = False #An entry lacking force_change will also lack old_updated so this gets handled later
            try:
                newExtra.old_updated = candidate.old_updated #Propogate until actually updated.
            except AttributeError:
                newExtra.old_updated = None

            oldUpdateTime = None
            updateTime = None
            if newExtra.old_updated is not None:
                oldUpdateTime = datetime.datetime.fromisoformat(newExtra.old_updated)
            if newExtra.updated is not None:
                updateTime = datetime.datetime.fromisoformat(newExtra.updated)
            newestUpdateTime = None
            newer = False
            if updateTime is None:
                newer = True  #Treating this as definitive because it's probably a result of an item being removed
            elif oldUpdateTime is None:
                newestUpdateTime = newExtra.updated
            elif updateTime > oldUpdateTime:
                newer = True
                newestUpdateTime = newExtra.updated
            else:
                newestUpdateTime = newExtra.old_updated

            if candidate.name != newExtra.name:
                info('  -> in folder_name "{}" an extra has changed name "{}" -> "{}"'.format(newitem.folder_name,candidate.name,newExtra.name))
                newExtra.old_name  = candidate.name
            if (candidate.md5 != None and candidate.md5 == newExtra.md5 and candidate.size == newExtra.size) or ( newExtra.unreleased and candidate.unreleased ):
                #Not released or MD5s match , so whatever the update was it doesn't matter
                newExtra.old_updated = newestUpdateTime
                newExtra.updated =  newestUpdateTime
            elif update_extras_strict:
                newExtra.updated = newestUpdateTime #Don't forget our *newest* update time.
                if newer:
                    info('  -> in folder_name "{}" an extra "{}" has perhaps been updated (update date {} -> {}) and has been marked for change."'.format(newitem.folder_name,newExtra.name,newExtra.old_updated,newExtra.updated))
                    newExtra.force_change = True
        else:
            #New file entry, presume changed
            newExtra.force_change = True


def fetch_product_download_links(session, product_id):
    """Return GOG product API downlink resolvers indexed by their file id."""
    if product_id is None:
        return {}
    response = request(session, GOG_API_URL + '/products/{}'.format(product_id),
                       args={'expand': 'downloads,expanded_dlcs'})
    product_data = response.json()
    links = {}

    def add_product(product):
        slug = product.get('slug')
        downloads = product.get('downloads') or {}
        for category in ('installers', 'patches', 'language_packs', 'bonus_content'):
            for download_group in downloads.get(category) or []:
                for download_file in download_group.get('files') or []:
                    api_downlink = download_file.get('downlink')
                    if api_downlink and slug:
                        file_id = urlparse(api_downlink).path.rstrip('/').split('/')[-1]
                        links[(slug, file_id)] = api_downlink
        for dlc in product.get('expanded_dlcs') or []:
            add_product(dlc)

    add_product(product_data)
    return links


def find_product_downlink(product_download_links, manual_url):
    if not product_download_links or not manual_url:
        return None
    path_parts = urlparse(manual_url).path.rstrip('/').split('/')
    if len(path_parts) < 2:
        return None
    return product_download_links.get((path_parts[-2], path_parts[-1]))


def fetch_checksum_url(session, api_downlink):
    if not api_downlink:
        return None
    response = request(session, api_downlink)
    return response.json().get('checksum')


def fetch_chunk_tree(response, session, api_downlink=None):
    chunk_url = None
    file_ext = os.path.splitext(urlparse(response.url).path)[1].lower()
    if file_ext not in SKIP_MD5_FILE_EXT:
        try:
            if api_downlink:
                chunk_url = fetch_checksum_url(session, api_downlink)
                if not chunk_url:
                    warn("no checksum URL found for {}".format(
                        unquote(urlparse(response.url).path.split('/')[-1])))
                    return None
            else:
                # Backwards compatibility for manifests made before api_downlink was stored.
                query = parse_qs(urlparse(response.url).query)
                uses_signed_prefix = all(key in query for key in ('wsSecret', 'wsTime', 'prefix'))
                if not uses_signed_prefix:
                    chunk_url = append_xml_extension_to_url_path(response.url)
                else:
                    warn("signed prefix required to fetch checksum data for {} but secret could not be retrieved".format(
                        unquote(urlparse(response.url).path.split('/')[-1])))
                    return None
            chunk_response = request(session,chunk_url,quiet_statuses=(404,))
            shelf_etree = xml.etree.ElementTree.fromstring(chunk_response.content)
            return  shelf_etree
        except requests.HTTPError as e:
            if not chunk_url:
                chunk_url = unquote(urlparse(response.url).path.split('/')[-1])
                warn("invalid downlink found for {}".format(chunk_url) + " . Leading to ")
            if e.response.status_code == 404:
                note_summarised('no md5 data', unquote(urlparse(response.url).path.split('/')[-1]), NO_MD5_MESSAGE)
            else:
                warn("unexpected error fetching md5 data for {}".format(chunk_url))
                debug("The handled exception was:")
                if rootLogger.isEnabledFor(logging.DEBUG):
                    log_exception('')
                debug("End exception report.")
            return None
        except xml.etree.ElementTree.ParseError:
            warn('xml parsing error occurred trying to get md5 data for {}'.format(chunk_url))
            debug("The handled exception was:")
            if rootLogger.isEnabledFor(logging.DEBUG):
                log_exception('')
            debug("End exception report.")
            return None
        except requests.exceptions.ConnectionError as e:
            warn("unexpected connection error fetching md5 data for {}".format(chunk_url) + " This error may be temporary. Please retry in 24 hours.")
            debug("The handled exception was:")
            if rootLogger.isEnabledFor(logging.DEBUG):
                log_exception('')
            debug("End exception report.")
            return None
        except requests.exceptions.ContentDecodingError as e:
            warn("unexpected content decoding error fetching md5 data for {}".format(chunk_url) + " This error may be temporary. Please retry in 24 hours.")
            debug("The handled exception was:")
            if rootLogger.isEnabledFor(logging.DEBUG):
                log_exception('')
            debug("End exception report.")
            return None
    return None

def fetch_file_info(d, fetch_md5,save_md5_xml,updateSession,product_api_context=None,diagnostic=False):
   # fetch file name/size
    #try:
    response= request_head(updateSession,d.href)
    #except ContentDecodingError as e:
        #info('decoding failed because getting 0 bytes')
        #response = e.response


    d.gog_data.headers = AttrDict()
    d.gog_data.original_headers = AttrDict()
    for key in response.headers.keys():
        d.gog_data.original_headers[key] = response.headers[key]
    for key in d.gog_data.original_headers:
        d.gog_data.headers[key.lower()] = d.gog_data.original_headers[key]
    server_name = unquote(urlparse(response.url).path.split('/')[-1])
    d.name = portable_file_name(server_name)
    if d.name != server_name:
        d.name_from_server = server_name          # only when it differs from the stored name
        warn('file name "%s" is not portable, stored as "%s"' % (_printable_name(server_name), d.name))
    else:
        d.pop('name_from_server', None)
    d.size = int(d.gog_data.headers['content-length'])



    # fetch file md5
    if fetch_md5:
        file_ext = os.path.splitext(urlparse(response.url).path)[1].lower()
        skip_md5_file_ext = SKIP_MD5_FILE_EXT
        if diagnostic:
            skip_md5_file_ext = []
        if file_ext not in skip_md5_file_ext:
            try:
                #warn(response.url)
                api_downlink = d.gog_data.get('api_downlink')
                query = parse_qs(urlparse(response.url).query)
                uses_signed_prefix = all(key in query for key in ('wsSecret', 'wsTime', 'prefix'))
                if not api_downlink and uses_signed_prefix and product_api_context is not None:
                    if product_api_context.get('download_links') is None:
                        product_api_context.download_links = fetch_product_download_links(
                            updateSession, product_api_context.product_id)
                    api_downlink = find_product_downlink(
                        product_api_context.download_links, d.get('manualUrl'))
                    if api_downlink:
                        d.gog_data.api_downlink = api_downlink
                    else:
                        d.gog_data.api_downlink_fallback = True
                        try:
                            #We don't use root_product_id but sense checking it helps validate that we haven't just coincidentally hit a number on a link of the wrong form.
                            root_product_id = urlparse(response.url).path.split("/")[3]
                            product_id = urlparse(response.url).path.split("/")[4]
                        except IndexError:
                            root_product_id = ''
                            product_id = ''
                        validProductID = False
                        try:
                            #sense check
                            _ = int(root_product_id)
                            _ = int(product_id)
                            validProductID = True
                        except ValueError:
                            warn('Could not extract product ID from URL:' + response.url + " . Abandoning attempt to generate Galaxy API Link for %s" % (d.href))
                        if (validProductID):
                            type = d.get('manualUrl').split("/")[-1]
                            if "installer" in type:
                                api_downlink = "https://api.gog.com/products/"+product_id+"/downlink/installer/" + type
                            elif "patch" in type:
                                api_downlink = "https://api.gog.com/products/"+product_id+"/downlink/patch/" + type
                            else:
                                try:
                                    bonusID = int(type)
                                    api_downlink = "https://api.gog.com/products/"+product_id+"/downlink/product_bonus/" + type
                                except ValueError:
                                    pass
                            if api_downlink:
                                d.gog_data.api_downlink = api_downlink
                if api_downlink:
                    tmp_md5_url = fetch_checksum_url(updateSession, api_downlink)
                    if not tmp_md5_url:
                        #Rewrite this to treat absence of checksum link at this point as authorative indicator that none exists
                        #Not possible, GOG has a checksum endpoint for all files, even ones where no XML has ever existed.
                        warn("no checksum URL found for {}".format(d.name))
                        tmp_md5_url = append_xml_extension_to_url_path(response.url)
                else:
                    tmp_md5_url = append_xml_extension_to_url_path(response.url)
                if api_downlink or not uses_signed_prefix:  #Only try to use the signed prefix path if we have a signature
                    md5_response = request(updateSession,tmp_md5_url,quiet_statuses=(404,))
                    shelf_etree = xml.etree.ElementTree.fromstring(md5_response.content)
                    d.gog_data.md5_xml = AttrDict()
                    d.gog_data.md5_xml.tag = shelf_etree.tag
                    for key in shelf_etree.attrib.keys():
                        d.gog_data.md5_xml[key] = shelf_etree.attrib.get(key)
                    if (save_md5_xml):
                        d.gog_data.md5_xml.text = md5_response.text
                    #d.gog_data.md5_xml.chunks = AttrDict()
                    #Too large need a better way to handle this
                    #for child in shelf_etree:
                        #d.gog_data.md5_xml.chunks[child.attrib['id']] = AttrDict()
                        #d.gog_data.md5_xml.chunks[child.attrib['id']].tag = child.tag
                        #for key in child.attrib.keys():
                        #    d.gog_data.md5_xml.chunks[child.attrib['id']][key] = child.attrib.get(key)
                        #if len(child) != 0:
                        #    warn('Unexpected MD5 Chunk Structure, please report to the maintainer')
                    d.md5 = shelf_etree.attrib['md5']
                    d.raw_updated = shelf_etree.attrib['timestamp']
                    d.updated = datetime.datetime.fromisoformat(d.raw_updated).replace(tzinfo=datetime.timezone.utc).isoformat() #Standardize #Only valid after 3.7 or maybe 3.11 ? #Assumes that timezone is UTC (might actually be GMT +2 (Poland) but even if so UTC is a far more consistent approximation than local time for most of the world)
                else:
                    warn("signed prefix required to fetch checksum data for {} but secret cannot be retrieved".format(d.name))
            except requests.HTTPError as e:
                if e.response.status_code == 404:
                    note_summarised('no md5 data', d.name, NO_MD5_MESSAGE)
                else:
                    warn("unexpected error fetching md5 data for {}".format(d.name))
                debug("The handled exception was:")
                if rootLogger.isEnabledFor(logging.DEBUG):
                    log_exception('')
                debug("End exception report.")
            except xml.etree.ElementTree.ParseError as e:
                warn('xml parsing error occurred trying to get md5 data for {}'.format(d.name))
                debug("The handled exception was:")
                if rootLogger.isEnabledFor(logging.DEBUG):
                    log_exception('')
                debug("End exception report.")
            except requests.exceptions.ConnectionError as e:
                warn("unexpected connection error fetching md5 data for {}".format(d.name) + " This error may be temporary. Please retry in 24 hours.")
                debug("The handled exception was:")
                if rootLogger.isEnabledFor(logging.DEBUG):
                    log_exception('')
                debug("End exception report.")
            except requests.exceptions.ContentDecodingError as e:
                warn("unexpected content decoding error fetching md5 data for {}".format(d.name) + " This error may be temporary. Please retry in 24 hours.")
                debug("The handled exception was:")
                if rootLogger.isEnabledFor(logging.DEBUG):
                    log_exception('')
                debug("End exception report.")
        else:
            d.md5_exempt = True
    if d.updated == None:
        d.raw_updated = d.gog_data.headers["last-modified"]
        d.updated = email.utils.parsedate_to_datetime(d.raw_updated).isoformat() #Standardize

def filter_downloads(out_list, downloads_list, lang_list, os_list,save_md5_xml,updateSession,product_api_context=None,diagnostic=False,lang_fallback=None):
    """filters any downloads information against matching lang and os, translates
    them, and extends them into out_list
    """
    filtered_downloads = []
    downloads_dict = dict(downloads_list)

    # hold list of valid languages languages as known by gogapi json stuff
    valid_langs = []
    for lang in lang_list:
        valid_langs.append(LANG_TABLE[lang])
    if set(VALID_LANG_TYPES) <= set(lang_list):
        # Nobody narrowed the languages (0.5.94: the default of update): a language that GOG offers and that has no code (yet) is kept too, under the name GOG sends. download,
        # verify, ... can only choose it once it has a code ([languages] in the config file); the entries are there then, without update --full.
        known_names = set(LANG_TABLE.values())
        valid_langs = valid_langs + [name for name in downloads_dict if name not in known_names]

    # Refactoring: with a fallback language every operating system gets the wanted languages if GOG offers it in
    # one of them, and the fallback language otherwise. Decided here, on GOG's data, before any file info is fetched.
    fallback_name = LANG_TABLE[lang_fallback] if lang_fallback else None
    languages_for_os = {}
    for os_type in os_list:
        offered = [lang for lang in downloads_dict if lang in valid_langs and downloads_dict[lang].get(os_type)]
        languages_for_os[os_type] = valid_langs if (offered or not fallback_name) else [fallback_name]

    # check if lang/os combo passes the specified filter
    for lang in downloads_dict:
        if lang in valid_langs or lang == fallback_name:
            for os_type in downloads_dict[lang]:
                if os_type in os_list and lang in languages_for_os[os_type]:
                    for download in downloads_dict[lang][os_type]:
                        tempd = download['manualUrl']
                        if tempd[:10] == "/downloads":
                            tempd = "/downlink" +tempd[10:]
                        hrefs = [GOG_HOME_URL + download['manualUrl']] #GOG_HOME_URL + tempd (this seem to be obsolete and always return forbidden)
                        href_ds = []
                        file_info_success = False
                        md5_success = False
                        unreleased = False
                        for href in hrefs:
                            if not (unreleased or (file_info_success and md5_success)):
                                debug("trying to fetch file info from %s" % href)
                                file_info_success = False
                                md5_success = False
                                # passed the filter, create the entry
                                d = AttrDict(desc=download['name'],
                                             os_type=os_type,
                                             lang=lang,
                                             version=download['version'],
                                             href= href,
                                             md5=None,
                                             blake3=None,
                                             name=None,
                                             size=None,
                                             prev_verified=False,
                                             old_name=None,
                                             unreleased = False,
                                             md5_exempt = False,
                                             gog_data = AttrDict(),
                                             updated = None,
                                             old_updated = None,
                                             force_change = False,
                                             old_force_change = None
                                             )
                                for key in download:
                                    try:
                                        tmp_contents = d[key]
                                        if tmp_contents != download[key]:
                                            debug("GOG Data Key, %s , for download clashes with Download Data Key storing detailed info in secondary dict" % key)
                                            d.gog_data[key] = download[key]
                                    except Exception:
                                        d[key] = download[key]
                                if d.gog_data.size == "0 MB":#Not Available
                                    warn("Unreleased File, Skipping Data Fetching %s" % d.desc)
                                    d.unreleased = True
                                    unreleased = True
                                else: #Available
                                    try:
                                        #head_response = request_head(updateSession,d.href)
                                        #with open('head_test_headers.txt', mode='w', encoding='utf-8') as w:
                                        #    w.write(str(head_response.headers))
                                        #shelf_head.etree = xml.etree.ElementTree.fromstring(head_response.content)
                                        fetch_file_info(d, True,save_md5_xml,updateSession,product_api_context,diagnostic)
                                        file_info_success = True
                                    except requests.HTTPError as e:
                                        warn("failed to fetch %s" % (d.href))
                                        try:
                                            d.provisional_name = unquote(urlparse(e.response.url).path.split('/')[-1])
                                        except Exception:
                                            warn("failed to generate provisional name")
                                            warn("The handled exception was:")
                                            log_exception('')
                                            warn("End exception report.")
                                    except Exception:
                                        warn("failed to fetch %s and because of non-HTTP Error" % (d.href))
                                        warn("The handled exception was:")
                                        log_exception('')
                                        warn("End exception report.")
                                    if d.md5_exempt == True or d.md5 != None:
                                        md5_success = True


                                href_ds.append([d,file_info_success,md5_success])
                        if unreleased:
                            debug("File Not Available For Manual Download Storing Canonical Link: %s" % d.href)
                            filtered_downloads.append(d)
                        elif file_info_success and md5_success: #Will be the current d because no more are created once we're successful
                            debug("Successfully fetched file info and md5 from %s" % d.href)
                            filtered_downloads.append(d)
                        else: #Check for first file info success since all MD5s failed.
                            any_file_info_success = False
                            for href_d in href_ds:
                                if not any_file_info_success:
                                    if (href_d[1]) == True:
                                        any_file_info_success = True
                                        filtered_downloads.append(href_d[0])
                                        note_summarised('no md5 data', href_d[0].name or href_d[0].href, NO_MD5_MESSAGE)
                            if not any_file_info_success:
                                #None worked so go with the canonical link
                                error("Could not fetch file info so using canonical link: %s" % href_ds[0][0].href)
                                filtered_downloads.append(href_ds[0][0])
    out_list.extend(filtered_downloads)


def filter_extras(out_list, extras_list,save_md5_xml,updateSession,product_api_context=None,diagnostic=False):
    """filters and translates extras information and adds them into out_list
    """
    filtered_extras = []

    for extra in extras_list:
        tempd = extra['manualUrl']
        if tempd[:10] == "/downloads":
            tempd = "/downlink" +tempd[10:]
        hrefs = [GOG_HOME_URL + extra['manualUrl']] #GOG_HOME_URL + tempd (this seem to be obsolete and always return forbidden)
        href_ds = []
        file_info_success = False
        md5_success = False
        unreleased = False
        for href in hrefs:
            if not (unreleased or file_info_success):
                debug("trying to fetch file info from %s" % href)
                file_info_success = False
                d = AttrDict(desc=extra['name'],
                             os_type='extra',
                             lang='',
                             version=None,
                             href= href,
                             md5=None,
                             blake3=None,
                             name=None,
                             size=None,
                             prev_verified=False,
                             old_name = None,
                             unreleased = False,
                             md5_exempt = False,
                             gog_data = AttrDict(),
                             updated = None,
                             old_updated = None,
                             force_change = False,
                             old_force_change = None
                             )
                for key in extra:
                    try:
                        tmp_contents = d[key]
                        if tmp_contents != extra[key]:
                            debug("GOG Data Key, %s , for extra clashes with Extra Data Key storing detailed info in secondary dict" % key)
                            d.gog_data[key] = extra[key]
                    except Exception:
                        d[key] = extra[key]
                if d.gog_data.size == "0 MB":#Not Available
                    debug("Unreleased File, Skipping Data Fetching %s" % d.desc)
                    d.unreleased = True
                    unreleased = True
                else:
                    try:
                        #head_response = request_head(updateSession,d.href)
                        #with open('head_test_headers.txt', mode='w', encoding='utf-8') as w:
                        #    w.write(str(head_response.headers))
                        fetch_file_info(d, True,save_md5_xml,updateSession,product_api_context,diagnostic)
                        file_info_success = True
                    except requests.HTTPError as e:
                        warn("failed to fetch %s" % d.href)
                        try:
                            d.provisional_name = unquote(urlparse(e.response.url).path.split('/')[-1])
                        except Exception:
                            warn("failed to generate provisional name")
                            warn("The handled exception was:")
                            log_exception('')
                            warn("End exception report.")
                    except Exception:
                        warn("failed to fetch %s because of non-HTTP Error" % d.href)
                        warn("The handled exception was:")
                        log_exception('')
                        warn("End exception report.")
                    if d.md5_exempt == True or d.md5 != None:
                        md5_success = True
                href_ds.append([d,file_info_success])
        if unreleased:
            debug("File Not Available For Manual Download Storing Canonical Link: %s" % d.href)
            filtered_extras.append(d)
        elif file_info_success and md5_success: #Will be the current d because no more are created once we're successful
            debug("Successfully fetched file info and md5 from %s" % d.href)
            filtered_extras.append(d)
        else: #Check for first file info success since all MD5s failed.
            any_file_info_success = False
            for href_d in href_ds:
                if not any_file_info_success:
                    if (href_d[1]) == True:
                        any_file_info_success = True
                        filtered_extras.append(href_d[0])
                        note_summarised('no md5 data', href_d[0].name or href_d[0].href, NO_MD5_MESSAGE)
            if not any_file_info_success:
                #None worked so go with the canonical link
                error("Could not fetch file info so using canonical link: %s" % href_ds[0][0].href)
                filtered_extras.append(href_ds[0][0])
    out_list.extend(filtered_extras)


def filter_dlcs(item, dlc_list, lang_list, os_list,save_md5_xml,updateSession,product_api_context=None,diagnostic=False,lang_fallback=None):
    """filters any downloads/extras information against matching lang and os, translates
    them, and adds them to the item downloads/extras

    dlcs can contain dlcs in a recursive fashion, and oddly GOG does do this for some titles.
    """
    for dlc_dict in dlc_list:
        base_title = dlc_dict['title']
        potential_title = base_title
        i = 1
        while potential_title in item.used_titles:
            potential_title = base_title + " (" + str(i) + ")"
            i = i + 1
        item.used_titles.append(potential_title)
        if urlparse(dlc_dict['backgroundImage']).path != "":
           item.bg_urls[potential_title] = dlc_dict['backgroundImage']
        if dlc_dict['cdKey'] != '':
            item.serials[potential_title] = dlc_dict['cdKey']
            if (not(item.serials[potential_title].isprintable())): #Probably encoded in UTF-16
                pserial = item.serials[potential_title]
                if (len(pserial) % 2): #0dd
                    pserial=pserial+"\x00"
                pserial = bytes(pserial,"UTF-8")
                pserial = pserial.decode("UTF-16")
                if pserial.isprintable():
                    item.serials[potential_title] = pserial
                else:
                    warn('DLC serial code is unprintable for %s, storing raw',potential_title)
        downloads_dict = dict(dlc_dict['downloads'])
        available_langs = list(downloads_dict.keys())
        available_os_types = dict()
        for available_lang in available_langs:
                available_os_types[available_lang] =  list(downloads_dict[available_lang].keys())
        item.available_langs[potential_title] = available_langs
        item.available_os_types[potential_title] = available_os_types
        filter_downloads(item.downloads, dlc_dict['downloads'], lang_list, os_list,save_md5_xml,updateSession,product_api_context,diagnostic,lang_fallback)
        filter_downloads(item.galaxyDownloads, dlc_dict['galaxyDownloads'], lang_list, os_list,save_md5_xml,updateSession,product_api_context,diagnostic,lang_fallback)
        filter_extras(item.extras, dlc_dict['extras'],save_md5_xml,updateSession,product_api_context,diagnostic)
        filter_dlcs(item, dlc_dict['dlcs'], lang_list, os_list,save_md5_xml,updateSession,product_api_context,diagnostic,lang_fallback)  # recursive

def merge_language_duplicates(entries, strictDupe):
    """The same installer file offered for several languages (same system, name and size, same md5 or one md5 unknown unless strictDupe) is stored once: the first entry stays and gets the
    other languages in other_langs (languages_of), the repeats are dropped. Before 0.5.95 the repeats were dropped by deDuplicateList without a trace, so the other languages found nothing.
    A repeat in the same language, an entry without a name, system or language, and a movie are left to deDuplicateList / as they are."""
    kept, result = {}, []
    for entry in entries:
        name, os_type, lang = entry.get('name'), entry.get('os_type'), entry.get('lang')
        if name is None or not os_type or not lang or os_type == MOVIE_OS_TYPE:
            result.append(entry)
            continue
        twin = None
        for other in kept.get((os_type, name, entry.get('size')), []):
            if other.get('md5') == entry.get('md5') or (not strictDupe and (other.get('md5') is None or entry.get('md5') is None)):
                twin = other
                break
        if twin is None:
            kept.setdefault((os_type, name, entry.get('size')), []).append(entry)
            result.append(entry)
        elif twin.lang == lang:
            result.append(entry)                       # the same language twice: deDuplicateList skips it as before
        else:
            if lang not in languages_of(twin):
                twin.other_langs = list(twin.get('other_langs') or []) + [lang]
            info('  -> %s is the same file (size/md5) for %s and %s: stored once, the entry for %s now serves %s as well' % (name, twin.lang, lang, twin.lang, lang))
    return result


def same_file_entry(a, b):
    """True if both entries are equal apart from the languages they serve (other_langs): that is how a file that is both a standalone and a Galaxy installer is recognised."""
    return dict((k, v) for k, v in a.items() if k != 'other_langs') == dict((k, v) for k, v in b.items() if k != 'other_langs')


def share_equal_entries(downloads, galaxyDownloads):
    """The entries of downloads that galaxyDownloads has too (same_file_entry); each serves the languages of both."""
    shared = []
    for entry in downloads:
        twins = [other for other in galaxyDownloads if same_file_entry(entry, other)]
        if twins:
            more = [lang for twin in twins for lang in (twin.get('other_langs') or []) if lang not in languages_of(entry)]
            if more:
                entry.other_langs = list(entry.get('other_langs') or []) + [lang for i, lang in enumerate(more) if lang not in more[:i]]
            shared.append(entry)
    return shared


def deDuplicateList(duplicatedList,existingItems,strictDupe):
    deDuplicatedList = []
    for update_item in duplicatedList:
        if update_item.name is not None:
            dummy_item = copy.copy(update_item)
            deDuplicatedName = deDuplicateName(dummy_item,existingItems,strictDupe)
            if deDuplicatedName is not None:
                if (update_item.name != deDuplicatedName):
                    info('  -> ' + update_item.name + ' already exists in this game entry with a different size and/or md5, this file renamed to ' + deDuplicatedName)
                    update_item.name = deDuplicatedName
                deDuplicatedList.append(update_item)
            else:
                info('  -> ' + update_item.name + ' already exists in this game entry with same size/md5, skipping adding this file to the manifest')
        else:
            #Placeholder for an item coming soon, pass through
            deDuplicatedList.append(update_item)
    return deDuplicatedList


def deDuplicateName(potentialItem,clashDict,strictDupe):
    try:
        #Check if Name Exists
        existingDict = clashDict[potentialItem.name]
        try:
            #Check if this md5 / size pair have already been resolved
            prevItemsCount = 0
            for key in existingDict:
                prevItemsCount += len(existingDict[key])
            md5list = existingDict[potentialItem.size]
            try:
                idx = md5list.index(potentialItem.md5)
            except ValueError:
                #Do this early, so we can abort early if need to rely on size match.
                existingDict[potentialItem.size].append(potentialItem.md5) #Mark as resolved
                if ((not strictDupe) and (None in md5list or potentialItem.md5 == None)):
                    return None
                else:
                    potentialItem.name = makeDeDuplicateName(potentialItem.name,prevItemsCount)
                    return deDuplicateName(potentialItem,clashDict,strictDupe)
            return None
        except KeyError:
            potentialItem.name = makeDeDuplicateName(potentialItem.name,prevItemsCount)
            existingDict[potentialItem.size] = [potentialItem.md5] #Mark as resolved
            return deDuplicateName(potentialItem,clashDict,strictDupe)
    except KeyError:
        #No Name Clash
        clashDict[potentialItem.name] = {potentialItem.size:[potentialItem.md5]}
        return potentialItem.name

def numbered_name(root, ext, count):
    """Insert "(count)" before the extension, e.g. setup.exe -> setup(1).exe.
    For GOG's multi-part .bin sets it goes before the part number: setup-1.bin -> setup(1)-1.bin.
    Refactoring: this rule used to be copy-pasted in makeDeDuplicateName and move_with_increment_on_clash."""
    if ext != ".bin":
        return root + "(" + str(count) + ")" + ext
    #bin file, adjust name to account for gogs weird extension method
    setDelimiter = root.rfind("-")
    try:
        setPart = int(root[setDelimiter+1:])
    except ValueError:
        #This indicators a false positive. The "-" found was part of the file name not a set delimiter.
        setDelimiter = -1
    if setDelimiter == -1:
        #not part of a bin file set , some other binary file , treat it like a non .bin file
        return root + "(" + str(count) + ")" + ext
    return root[:setDelimiter] + "(" + str(count) + ")" + root[setDelimiter:] + ext

def makeDeDuplicateName(name,prevItemsCount):
    # Refactoring (fix): uses path_preserving_split_ext, so names without an extension no longer raise ValueError.
    root,ext = path_preserving_split_ext(name)
    return numbered_name(root, ext, prevItemsCount)


def check_skip_file(fname, skipfiles):
    # return pattern that matched, or None
    for skipf in skipfiles:
        if fnmatch(fname, skipf):
            return skipf
    return None

def process_path(path):
    fpath = path
    fpath = os.path.abspath(fpath)
    raw_fpath = '\\\\?\\%s' % fpath
    return raw_fpath

def is_numeric_id(s):
    try:
        int(s)
        return True
    except (ValueError, TypeError):  # Refactoring (fix): TypeError added, so None and other non-strings return False
        return False

def md5_xml_url(url):
    """Build the URL of the MD5 XML file that belongs to a download URL. Returns (xml_url, had_prefix).

    '.xml' is appended to the URL path and, when the URL has a 'prefix' query parameter (the older
    signed-URL format), to that too. had_prefix is False for URLs without that parameter, such as the
    newer CDN URLs that carry the access token in the path.
    Refactoring: split out of append_xml_extension_to_url_path so it is pure and unit-testable."""
    parsed = urlparse(url)
    parsed_query = parse_qs(parsed.query)
    had_prefix = True
    try:
        parsed_query['prefix'][0]=parsed_query['prefix'][0] + ".xml"
        encoded_query = urlencode(parsed_query,doseq=True)
        parsed = parsed._replace(query=encoded_query)
    except KeyError:
        had_prefix = False
    xml_url = urlunparse(parsed._replace(path = parsed.path + ".xml")).replace('%28','(').replace('%29',')').replace('%2F','/') #Thanks to pasbeg
    return xml_url, had_prefix

def append_xml_extension_to_url_path(url):
    xml_url, had_prefix = md5_xml_url(url)
    if not had_prefix:
        note_summarised("md5 url without 'prefix'", unquote(urlparse(url).path.split('/')[-1]),
                            "The MD5 URL for {count} file(s) had no 'prefix' query parameter, so '.xml' was appended to the URL path instead "
                            "(typical for GOG's newer CDN URLs, which carry the access token in the path). This is harmless if the MD5s were found; "
                            "if many files also report missing MD5 data, the URL format has probably changed again, please report it to the maintainer.")
    return xml_url

class GogArgumentParser(argparse.ArgumentParser):
    """ArgumentParser which also accepts each legacy single-dash long option
    (e.g. -skipos) in GNU style (--skipos). The single-dash spellings keep
    working exactly as before; the aliases map to the same dest."""

    @staticmethod
    def _add_aliases(names):
        extra = tuple('-' + n for n in names
                      if n.startswith('-') and not n.startswith('--') and len(n) > 2
                      and ('-' + n) not in names)
        return names + extra

    def add_argument(self, *names, **kwargs):
        return super(GogArgumentParser, self).add_argument(*self._add_aliases(names), **kwargs)

    def _wrap_group(self, group):
        plain_add = group.add_argument
        group.add_argument = lambda *names, **kwargs: plain_add(*self._add_aliases(names), **kwargs)
        return group

    def add_argument_group(self, *args, **kwargs):
        return self._wrap_group(super(GogArgumentParser, self).add_argument_group(*args, **kwargs))

    def add_mutually_exclusive_group(self, *args, **kwargs):
        return self._wrap_group(super(GogArgumentParser, self).add_mutually_exclusive_group(*args, **kwargs))


def add_common_flags(parser):
    """Options shared by every sub-command."""
    parser.add_argument('-nolog', action='store_true', help="doesn't write log file gogrepo.log")
    parser.add_argument('-debug', action='store_true', help="Includes debug messages")
    parser.add_argument('-usebackup', action='store_true',
                        help="if the manifest is missing or damaged and a backup copy exists (gog-manifest.dat.bak), use the backup without asking. For scheduled runs, which cannot be asked and would otherwise stop")
    parser.add_argument('-manifestformat', choices=['json', 'legacy'], default='json',
                        help="file format used when the manifest is saved: json (default: fast, readable in any text editor) or legacy (the original format, for other gogrepo versions). Both formats can always be read.")


def validate_lang_and_os(args):
    """Exit with an error if a language/os given on the command line (or in the config file) is unknown. The value `all` stands for every operating system / language
    (for `list`, which filters only when it is asked to: no filter); it cannot be combined with other values."""
    for option, values in (('-lang', args.lang), ('-os', args.os)):
        if 'all' in values and len(values) > 1:
            error('error: %s all cannot be combined with other values (%s)' % (option, ' '.join(values)))
            raise SystemExit(1)
    if args.lang == ['all']:
        args.lang = [] if args.command == 'list' else list(VALID_LANG_TYPES)
    if args.os == ['all']:
        args.os = [] if args.command == 'list' else list(VALID_OS_TYPES)

    for lang in args.lang + args.skiplang:
        if lang not in VALID_LANG_TYPES:
            error('error: specified language "%s" is not one of the valid languages %s' % (lang, VALID_LANG_TYPES))
            raise SystemExit(1)

    for os_type in args.os + args.skipos:
        if os_type not in VALID_OS_TYPES:
            error('error: specified os "%s" is not one of the valid os types %s' % (os_type, VALID_OS_TYPES))
            raise SystemExit(1)


# ---------------------------------------------------------------------------------------------
# Finding games by id or name (-ids, -skipids and the list command)
# ---------------------------------------------------------------------------------------------
# Marks that are dropped from names (not turned into a space): trade mark signs and apostrophes.
_NAME_MARKS = dict.fromkeys(map(ord, u"\u2122\u00ae\u00a9\u2120'\u2019\u02bc`"))
SUGGESTION_CUTOFF = 0.6        # how alike a name must be to be suggested (0 to 1)
SUGGESTION_LIMIT = 3           # how many games are suggested at most


def normalize_name(text):
    """A game name in a form that ignores case, accents, punctuation, underscores and spacing, so that the name shown on GOG
    ('Ultima(tm) IV: Quest of the Avatar') and the title used in file names ('ultima_iv_quest_of_the_avatar') become the same.
    Letters of every script are kept as they are (only accents on Latin letters are dropped)."""
    text = unicodedata.normalize('NFKC', str(text).translate(_NAME_MARKS))
    kept = []
    for char in text:
        if ord(char) < 0x250:       # Latin letters: drop the accents (e acute -> e)
            char = ''.join(c for c in unicodedata.normalize('NFKD', char) if not unicodedata.combining(c))
        kept.append(char if char and all(c.isalnum() or unicodedata.category(c)[0] == 'M' for c in char) else ' ')
    return ' '.join(''.join(kept).casefold().split())


def game_names(game):
    """The names a game is known by: its title (as used in folder names and by -ids) and its long title (as shown on GOG)."""
    names = [game.title]
    long_title = getattr(game, 'long_title', None)
    if long_title and long_title != game.title:
        names.append(long_title)
    return names


def describe_game(game):
    return '%s (id %s, %s)' % (game.title, game.id, getattr(game, 'long_title', game.title))


def _name_index(items):
    """{normalised name: [games with that name]}"""
    index = {}
    for game in items:
        for name in game_names(game):
            key = normalize_name(name)
            found = index.setdefault(key, []) if key else []
            if not found or found[-1] is not game:
                found.append(game)
    return index


def _name_score(key, words, name):
    """How much a (normalised) name looks like what was typed: 1 = the same, 0.8-0.9 = contains all the words, less = alike."""
    if key == name:
        return 1.0
    if all(word in name for word in words):
        return 0.9 if name.startswith(key) else 0.8
    matcher = difflib.SequenceMatcher(None, key, name)
    best = matcher.ratio() if matcher.real_quick_ratio() >= SUGGESTION_CUTOFF and matcher.quick_ratio() >= SUGGESTION_CUTOFF else 0.0
    name_words = name.split()
    if name_words:         # a typo in one word should not spoil the match of the others
        total = 0.0
        for word in words:
            top = 0.0
            for name_word in name_words:
                m = difflib.SequenceMatcher(None, word, name_word)
                if m.real_quick_ratio() > top and m.quick_ratio() > top:
                    top = max(top, m.ratio())
            total += top
        best = max(best, 0.9 * total / len(words))
    return best


def suggest_games(items, query, limit=SUGGESTION_LIMIT):
    """The games whose names are most like the query (a typo, a part of the name, other word order), best first."""
    key = normalize_name(query)
    if len(key) < 3:
        return []
    words = key.split()
    scored = []
    for game in items:
        best = max(_name_score(key, words, normalize_name(name)) for name in game_names(game))
        if best >= SUGGESTION_CUTOFF:
            scored.append((-best, game.title, game))
    scored.sort(key=lambda entry: (entry[0], entry[1]))
    return [entry[2] for entry in scored[:limit]]


def search_games(items, terms):
    """The games whose title, name or id contain all of the words (in any order and any case), best matches first. A word that
    is only digits also matches the start or any part of the id if it has at least 4 digits."""
    terms = [str(term) for term in terms if str(term).strip()]
    if not terms:
        return sorted(items, key=lambda game: game.title)       # nothing asked for: all games
    key = normalize_name(' '.join(terms))
    words = key.split()
    if not words:
        return []                                               # only punctuation: that matches no game
    found = []
    for game in items:
        names = [normalize_name(name) for name in game_names(game)]
        text, id_text = ' '.join(names), str(game.id)
        if not all(word in text or (word.isdigit() and len(word) >= 4 and word in id_text) for word in words):
            continue
        rank = 0 if (key in names or key == id_text) else 1 if any(name.startswith(key) for name in names) else 2
        found.append((rank, game.title, game))
    found.sort(key=lambda entry: (entry[0], entry[1]))
    return [entry[2] for entry in found]


class IdResolution(object):
    """What -ids (or -skipids) means in the manifest."""
    def __init__(self):
        self.selected = set()   # the ids of the games that were meant
        self.notes = []         # games that were found by their name, not by their exact title or id
        self.problems = []      # (what, why, message): something that matches no game, or several games


def resolve_game_ids(items, ids, option='-ids'):
    """Which of the games do these ids mean? An id (number) or an exact title selects a game, as always. A name that is only
    different in case, accents, punctuation, underscores or spacing ('Beneath a Steel Sky (1994)') selects it too, if it fits one
    game. Anything else is a problem, with the games that look most like it, and a hint when the words of one name were typed
    without quotes. A game is never selected because it looks a bit like what was typed."""
    result = IdResolution()
    by_title = dict((game.title, game) for game in items)
    by_id = dict((str(game.id), game) for game in items)
    index = _name_index(items)
    ids = [str(i) for i in ids]
    unmatched = []
    for position, query in enumerate(ids):
        game = by_title.get(query) or by_id.get(query)
        if game is not None:
            result.selected.add(game.id)
            continue
        found = index.get(normalize_name(query), []) if normalize_name(query) else []
        if len(found) == 1:
            result.selected.add(found[0].id)
            result.notes.append("%s '%s' is taken as %s" % (option, query, describe_game(found[0])))
        elif len(found) > 1:
            result.problems.append(('%s %s' % (option, query), 'could be several games',
                                    "%s '%s' could be any of these games, so none was chosen; use the id or the exact title: %s"
                                    % (option, query, '; '.join(describe_game(game) for game in found))))
        else:
            unmatched.append(position)
    # words of one name that were typed without quotes (-ids Beneath a Steel Sky)
    explained = set()
    start = 0
    while start < len(unmatched):
        stop = start
        while stop + 1 < len(unmatched) and unmatched[stop + 1] == unmatched[stop] + 1:
            stop += 1                                   # unmatched[start:stop+1] are next to each other on the command line
        first = start
        while first < stop:
            for last in range(stop, first, -1):
                words = ids[unmatched[first]:unmatched[last] + 1]
                found = index.get(normalize_name(' '.join(words)), [])
                if len(found) == 1:
                    shown = ' '.join("'%s'" % word for word in words)
                    result.problems.append(('%s %s' % (option, ' '.join(words)), 'name typed without quotes',
                                            '%s %s look like the name of one game that was split into words: %s. A name with spaces '
                                            'must be in quotes: %s "%s"' % (option, shown, describe_game(found[0]), option,
                                                                           ' '.join(words))))
                    explained.update(range(unmatched[first], unmatched[last] + 1))
                    first = last
                    break
            first += 1
        start = stop + 1
    for position in unmatched:
        if position in explained:
            continue
        suggestions = suggest_games(items, ids[position])
        result.problems.append(('%s %s' % (option, ids[position]), 'no such game',
                                "%s '%s' matches no game in the manifest.%s" % (
                                    option, ids[position],
                                    ' Did you mean: %s?' % '; '.join(describe_game(game) for game in suggestions) if suggestions
                                    else " ('list' shows the games; 'list <words>' searches them.)")))
    return result


def report_id_resolution(result):
    for note in result.notes:
        info(note)
    for what, why, message in result.problems:
        error(message)
        run_report.fail(what, why)


def resolve_ids_and_report(items, ids, option='-ids'):
    """The ids of the games that -ids (or -skipids) means; what does not match is logged and counts as a failed run."""
    result = resolve_game_ids(items, ids, option)
    report_id_resolution(result)
    return result.selected


# ---------------------------------------------------------------------------------------------
# Library tags (-tags and -skiptags; entry 39)
# ---------------------------------------------------------------------------------------------
# The tags are the ones you made in your GOG library. GOG sends them with the product list: every product has a list of tag ids,
# and the whole answer has the list of {id, name}. update stores the NAMES in the field tag_names of each game in the manifest
# (also for games it does not fetch again), and the other commands read them from there.
def tag_key(name):
    """A tag name in the form that is compared: case, accents, punctuation and spacing do not matter."""
    return normalize_name(name)


def tag_map_of(json_data):
    """{tag id (text): tag name} from a page of the product list."""
    tag_map = {}
    for tag in (json_data.get('tags') or []):
        if isinstance(tag, dict) and tag.get('id') is not None and tag.get('name'):
            tag_map[str(tag['id'])] = str(tag['name'])
    return tag_map


def product_tag_names(product, tag_map):
    """The names of the tags of one product of the product list. A tag id with no known name is kept as the id, so that it
    can still be used."""
    names = []
    for tag in (product.get('tags') or []):
        if isinstance(tag, dict):
            name = tag.get('name') or tag_map.get(str(tag.get('id')))
        else:
            name = tag_map.get(str(tag))
            if name is None:
                name = str(tag)
        if name and str(name) not in names:
            names.append(str(name))
    return names


def game_tag_names(game):
    return list(getattr(game, 'tag_names', None) or [])


def game_has_any_tag(game, keys):
    return bool(set(tag_key(name) for name in game_tag_names(game)) & keys)


def tag_keys(tags):
    return set(key for key in (tag_key(tag) for tag in tags) if key)


class TagSelection(object):
    def __init__(self):
        self.selected = None     # ids of the games that have one of the -tags (None: -tags was not used)
        self.skipped = set()     # ids of the games that have one of the -skiptags
        self.problems = []       # (what, why, message)
        self.fatal = False       # nothing can be decided (the manifest has no tag data)


def select_games_by_tags(items, tags, skiptags, notags=False):
    """Which games do -tags, -skiptags and -notags mean? A game matches -tags if it has ANY of the tags; -notags selects the games that have no
    tag at all (it is never combined with -tags). A tag that no game has is a problem, with the tags that exist, and a hint when the words of
    one tag were typed without quotes."""
    result = TagSelection()
    known = {}
    for game in items:
        for name in game_tag_names(game):
            known.setdefault(tag_key(name), name)
    if not any('tag_names' in game for game in items):
        result.fatal = True
        result.problems.append(('-tags' if tags else '-notags' if notags else '-skiptags', 'no tag data',
                                "The manifest holds no tag data yet. Run 'update' once: it reads your tags from GOG and keeps them in the manifest."))
        return result

    def check(option, wanted):
        unmatched = [tag for tag in wanted if tag_key(tag) and tag_key(tag) not in known]
        shown = ('Tags in the manifest: %s.' % ', '.join(sorted(known.values(), key=str.casefold))) if known else 'No game in the manifest has a tag.'
        joined = ' '.join(unmatched)
        for tag in unmatched:
            hint = ''
            if len(unmatched) > 1 and tag_key(joined) in known:
                hint = ' The words %s look like one tag that was split into words: %s. A tag with spaces must be in quotes: %s "%s".' % (
                    ' '.join("'%s'" % word for word in unmatched), known[tag_key(joined)], option, joined)
            result.problems.append(('%s %s' % (option, tag), 'no such tag',
                                    "%s '%s' matches no game in the manifest.%s %s" % (option, tag, hint, shown)))
    check('-tags', tags)
    check('-skiptags', skiptags)
    if tags:
        keys = tag_keys(tags)
        result.selected = set(game.id for game in items if game_has_any_tag(game, keys))
    elif notags:
        result.selected = set(game.id for game in items if 'tag_names' in game and not game_tag_names(game))     # an entry without tag data is unknown, not tagless
    if skiptags:
        keys = tag_keys(skiptags)
        result.skipped = set(game.id for game in items if game_has_any_tag(game, keys))
    return result


def apply_tag_options(args):
    """For download, verify, import and backup: turns -tags and -skiptags into the ids that -ids / -skipids already handle, so those
    commands need no change. -tags together with -ids means the games that are in both. Returns False when nothing is left to do
    (or nothing can be decided); an empty selection must never fall through as 'all games'."""
    tags, skiptags, notags = list(args.tags or []), list(args.skiptags or []), bool(getattr(args, 'notags', False))
    if not tags and not skiptags and not notags:
        return True
    items = load_manifest(require_existing=True)
    selection = select_games_by_tags(items, tags, skiptags, notags)
    for what, why, message in selection.problems:
        error(message)
        run_report.fail(what, why)
    if selection.fatal:
        return False
    if tags or notags:
        chosen = set(selection.selected)
        if args.ids:
            resolved = resolve_game_ids(items, args.ids, '-ids')
            report_id_resolution(resolved)
            chosen &= resolved.selected
        chosen -= selection.skipped
        if not chosen:
            if notags:
                warn('no game without tags%s' % (' matches -ids' if args.ids else ' in the manifest'))
            else:
                warn('no game matches the tag(s) {%s}%s' % (', '.join(tags), ' and -ids' if args.ids else ''))
            return False
        if notags:
            info('-notags%s: %d game(s)' % (' with -ids' if args.ids else '', len(chosen)))
        else:
            info('-tags {%s}%s: %d game(s)' % (', '.join(tags), ' with -ids' if args.ids else '', len(chosen)))
        args.ids = [str(game_id) for game_id in sorted(chosen, key=str)]
    if skiptags:
        info('-skiptags {%s}: skipping %d game(s)' % (', '.join(skiptags), len(selection.skipped)))
        args.skipids = list(args.skipids or []) + [str(game_id) for game_id in sorted(selection.skipped, key=str)]
    return True


# --- the list command ---
def _char_width(char):
    """Columns a character takes on the screen: 0 for combining accents and for invisible characters (byte-order mark, zero-width space,
    soft hyphen, variation selectors: the categories Mn, Me, Cf, Cc), 2 for wide Chinese, Japanese and Korean characters, else 1."""
    if unicodedata.combining(char) or unicodedata.category(char) in ('Mn', 'Me', 'Cf', 'Cc'):
        return 0
    return 2 if unicodedata.east_asian_width(char) in ('W', 'F') else 1


def _display_width(text):
    return sum(_char_width(c) for c in text)


def _fit(text, width):
    """The text, cut to a width on the screen (Chinese, Japanese and Korean characters are two wide), ending in ... if cut."""
    if _display_width(text) <= width:
        return text
    kept, used = '', 0
    for char in text:
        if used + _char_width(char) > width - 3:
            break
        kept, used = kept + char, used + _char_width(char)
    return kept + '...'


def _pad(text, width, right=False):
    gap = ' ' * max(0, width - _display_width(text))
    return gap + text if right else text + gap


LIST_OS_NAMES = {'windows': 'win', 'linux': 'lin', 'mac': 'mac', MOVIE_OS_TYPE: 'vid'}


def cmd_list(words, os_list, skipos_list, lang_list, skiplang_list, output_format='table', tags=(), skiptags=(), notags=False):
    """Shows the games in the manifest, or the ones that match the words. Needs no login and no network. -tags and -skiptags (the tags of your
    GOG library, kept in the manifest by update) and -notags (only the games without any tag) work as in download, verify, import and backup;
    they also select movies, if the movies have tags."""
    all_items = items = load_manifest(require_existing=True)
    tags, skiptags = list(tags or []), list(skiptags or [])
    if tags or skiptags or notags:
        selection = select_games_by_tags(all_items, tags, skiptags, notags)
        for what, why, message in selection.problems:
            error(message)
            run_report.fail(what, why)
        if selection.fatal:
            return
        items = [game for game in all_items if (selection.selected is None or game.id in selection.selected) and game.id not in selection.skipped]
        if not items:
            if not selection.problems:          # an unknown tag was reported above
                error('no game matches the tag filter: %s.' % '; '.join(part for part in ('-tags ' + ' '.join(tags) if tags else '', '-notags' if notags else '', '-skiptags ' + ' '.join(skiptags) if skiptags else '') if part))
                run_report.fail('list', 'no game matches the tags')
            return
    wanted_langs = set(LANG_TABLE[lang] for lang in lang_list)
    skipped_langs = set(LANG_TABLE[lang] for lang in skiplang_list)
    code_of = dict((name, code) for code, name in LANG_TABLE.items())
    filtered = bool(os_list or skipos_list or lang_list or skiplang_list)

    def shown_langs(entry):
        """The languages of the entry that the filter lets through (an entry can serve several, see languages_of)."""
        return [lang for lang in languages_of(entry) if (not lang_list or lang in wanted_langs) and lang not in skipped_langs]

    def passes(entry):
        return ((not os_list or os_selected(entry, os_list)) and entry.os_type not in skipos_list       # a movie's files belong to every OS
                and bool(shown_langs(entry)))

    files_of, candidates = {}, []
    for game in items:
        every_installer = [e for kind in ('downloads', 'galaxyDownloads', 'sharedDownloads') for e in getattr(game, kind, [])]
        installers = [e for e in every_installer if passes(e)]
        if filtered and every_installer and not installers:
            continue                    # it has installers, but none for this system / language. A game with no installer at all (only extras, which
                                        # belong to no system or language, or nothing) stays: the filter has nothing to decide about it, as in download
        files_of[id(game)] = (installers, list(getattr(game, 'extras', [])))
        candidates.append(game)
    found = search_games(candidates, words)
    if not found:
        shown = ' '.join(words)
        filter_text = '; '.join(part for part in ('-os ' + ' '.join(os_list) if os_list else '', '-skipos ' + ' '.join(skipos_list) if skipos_list else '',
                                                  '-lang ' + ' '.join(lang_list) if lang_list else '', '-skiplang ' + ' '.join(skiplang_list) if skiplang_list else '',
                                                  '-tags ' + ' '.join(tags) if tags else '', '-notags' if notags else '', '-skiptags ' + ' '.join(skiptags) if skiptags else '') if part)
        filter_note = ' The filter in use is: %s (typed, or the defaults from the config file).' % filter_text if filter_text else ''
        if words:
            hidden = search_games(items, words) if filtered else []        # the games the words fit, before the filter took some out
            if hidden:
                names = ', '.join(game.title for game in hidden[:5]) + (' and %d more' % (len(hidden) - 5) if len(hidden) > 5 else '')
                error("%d game%s match%s '%s' (%s) but none has files for the chosen operating system / language.%s"
                      % (len(hidden), '' if len(hidden) == 1 else 's', 'es' if len(hidden) == 1 else '', shown, names, filter_note))
                run_report.fail('list %s' % shown, 'no matching game has files for this operating system / language')
            else:
                suggestions = suggest_games(items, shown)
                error("no game matches '%s'.%s" % (shown, ' Did you mean: %s?' % '; '.join(describe_game(g) for g in suggestions)
                                                  if suggestions else ''))
                run_report.fail('list %s' % shown, 'no game matches')
        elif filtered:
            error('no game has files for this operating system / language.%s' % filter_note)
            run_report.fail('list', 'no game has files for this operating system / language')
        else:
            info('the manifest has no games')
        return
    if output_format == 'ids':
        for game in found:
            print(game.title)
    else:
        rows = []
        for game in found:
            installers, extras = files_of[id(game)]
            everything = installers + extras
            rows.append((str(game.id), game.title, getattr(game, 'long_title', game.title),
                         'movie' if media_of(game) == GOG_MEDIA_TYPE_MOVIE else 'game',
                         ','.join(LIST_OS_NAMES.get(o, o) for o in sorted(set(e.os_type for e in installers))) or '-',
                         ','.join(sorted(code_of.get(l, l) for l in set(l for e in installers for l in shown_langs(e)))) or '-',
                         str(len(everything)), pretty_size(sum(getattr(e, 'size', 0) or 0 for e in everything))))
        header = ('ID', 'TITLE', 'NAME', 'MEDIA', 'OS', 'LANG', 'FILES', 'SIZE')
        widths = [max(_display_width(r[i]) for r in rows + [header]) for i in range(8)]
        if sys.stdout.isatty():                                      # on a screen: make it fit (the name first, then the title)
            room = shutil.get_terminal_size((120, 24)).columns - 1 - 2 * 7
            for column in (2, 1):
                over = sum(widths) - room
                if over > 0:
                    widths[column] = max(12, widths[column] - over)
        for row in [header] + rows:
            cells = [_pad(_fit(row[i], widths[i]), widths[i], right=i in (0, 6, 7)) for i in range(8)]
            print('  '.join(cells).rstrip())
    info('%d of %d games' % (len(found), len(all_items)))


def build_parser():
    """All commands and flags. Returns (parser, the sub-parsers by command name)."""
    p1 = GogArgumentParser(description='%s (%s)' % (__appname__, __url__), add_help=False)
    sp1 = p1.add_subparsers(help='command', dest='command', title='commands')
    sp1.required = True

    g1 = sp1.add_parser('login', help='Login to GOG ( using a GOG or Galaxy Account only ) and save a local copy of your authenticated token')
    g1.add_argument('username', action='store', help='GOG username/email', nargs='?', default=None)
    g1.add_argument('password', action='store', help='GOG password (deprecated: visible in shell history and process lists, omit it to be prompted securely)', nargs='?', default=None)
    g1.add_argument('-browser', action='store_true', help="sign in with a web browser instead of with a user name and password typed here: use this when GOG shows a captcha or the automatic login stops working. The sign-in page is opened (or its address is shown), and you paste the address the browser ends up on. Username and password are not used.")
    add_common_flags(g1)


    g1 = sp1.add_parser('update', help='Update locally saved game manifest from GOG server')
    g1.add_argument('-resumemode',action="store",choices=['noresume','resume','onlyresume'],default='resume',help="how to handle resuming if necessary")
    g1.add_argument('-strictverify',action="store_true",help="clear previously verified unless md5 match")
    g1.add_argument('-strictdupe',action="store_true",help="missing MD5s do not default to checking only file size (missing MD5s only match other missing MD5s rather than any value)")
    g1.add_argument('-lenientdownloadsupdate',action="store_false",help="Does not mark installers for updating, even if size and name match,  if the last updated time has changed and MD5s are not available or do not match")
    g1.add_argument('-strictextrasupdate',action="store_true",help="Marks extras for updating, even if size and name match,  if the last updated time has changed and MD5s are not available or do not match  ")
    g1.add_argument('-md5xmls',action="store_true",help="Downloads the MD5 XML files for each item (where available) and outputs them to " + MD5_DIR_NAME)
    g1.add_argument('-nochangelogs',action="store_true",help="Skips saving the changelogs for games")
    g2 = g1.add_mutually_exclusive_group()
    g2.add_argument('-os', action='extend', help="operating system(s) to keep in the manifest (default: all; `all` also works)", nargs='*', default=[])
    g2.add_argument('-skipos', action='store', help='skip operating system(s)', nargs='*', default=[])
    g3 = g1.add_mutually_exclusive_group()
    g3.add_argument('-lang', action='extend', help="game language(s) to keep in the manifest (default: all; `all` also works)", nargs='*', default=[])
    g3.add_argument('-skiplang', action='store', help='skip game language(s)', nargs='*', default=[])
    g1.add_argument('-skiphidden',action='store_true',help='skip games marked as hidden')
    g1.add_argument('-installers', action='store', choices = ['standalone','both'], default = 'standalone',  help='GOG Installer type to use: standalone or both galaxy and standalone. Default: standalone (Deprecated)')
    g4 = g1.add_mutually_exclusive_group()  # below are mutually exclusive
    g4.add_argument('-standard', action='store_true', help='new and updated games only (default unless -ids used)')
    g4.add_argument('-skipknown', action='store_true', help='skip games already known by manifest')
    g4.add_argument('-updateonly', action='store_true', help='only games marked with the update tag')
    g4.add_argument('-full', action='store_true', help='all games on your account (default if -ids used)')
    g5 = g1.add_mutually_exclusive_group()  # below are mutually exclusive
    g5.add_argument('-ids', action='store', help='id(s)/titles(s) of (a) specific game(s) to update', nargs='*', default=[])
    g5.add_argument('-skipids', action='store', help='id(s)/titles(s) of (a) specific game(s) not to update', nargs='*', default=[])
    gt = g1.add_mutually_exclusive_group()  # below are mutually exclusive
    gt.add_argument('-tags', action='store', help='only the games with one of these tags of your GOG library (any of them); with -ids: the games in both', nargs='*', default=[])
    gt.add_argument('-notags', action='store_true', help='only the games that have no tag at all in your GOG library (not together with -tags)')
    g1.add_argument('-skiptags', action='store', help='skip the games with one of these tags of your GOG library', nargs='*', default=[])
    g1.add_argument('-movies', action='store_true', help='also put your GOG movies into the manifest (opt-in: a movie can be many gigabytes). Movies are not chosen by -os; without this switch an update leaves the movies of the manifest as they are')
    g1.add_argument('-moviequality', action='store', default='best', help='which video variants of a movie to take: best (the highest resolution, the default), all, a quality such as 1080p or 720p or dvd, max:<quality> (the best that is not above it, e.g. max:1080p), or a list in the order of preference (1080p,720p); if none of the listed is offered the best is taken. Subtitles are always taken')
    g1.add_argument('-wait', action='store', type=float,
                    help='wait this long in hours before starting', default=0.0)  # sleep in hr
    g1.add_argument('-diagnostic', action='store_true', help = "More exhaustively probes GOG for data in preparation for the diagnostics command. This causes slower updates and will generate more warning messages. ")
    add_common_flags(g1)


    g1 = sp1.add_parser('download', help='Download all your GOG games and extra files')
    g1.add_argument('savedir', action='store', help='directory to save downloads to', nargs='?', default=GAME_STORAGE_DIR)
    g1.add_argument('-dryrun', action='store_true', help='display, but skip downloading of any files')
    g1.add_argument('-skipgalaxy', action='store_true', help='skip downloading Galaxy installers (Deprecated)' )
    g1.add_argument('-skipstandalone', action='store_true', help='skip downloading standlone installers (Deprecated)')
    g1.add_argument('-skipshared', action = 'store_true', help ='skip downloading installers shared between Galaxy and standalone (Deprecated)')
    g2 = g1.add_mutually_exclusive_group()
    g2.add_argument('-skipextras', action='store_true', help='skip downloading of any GOG extra files')
    g2.add_argument('-skipgames', action='store_true', help='skip downloading of any GOG game files (deprecated, use -skipgalaxy -skipstandalone -skipshared instead)')
    g3 = g1.add_mutually_exclusive_group()  # below are mutually exclusive
    g3.add_argument('-ids', action='store', help='id(s) or title(s) of the game in the manifest to download', nargs='*', default=[])
    g3.add_argument('-skipids', action='store', help='id(s) or title(s) of the game(s) in the manifest to NOT download', nargs='*', default=[])
    gt = g1.add_mutually_exclusive_group()  # below are mutually exclusive
    gt.add_argument('-tags', action='store', help='only the games with one of these tags of your GOG library (any of them); with -ids: the games in both', nargs='*', default=[])
    gt.add_argument('-notags', action='store_true', help='only the games that have no tag at all in your GOG library (not together with -tags)')
    g1.add_argument('-skiptags', action='store', help='skip the games with one of these tags of your GOG library', nargs='*', default=[])
    g3.add_argument('-id', action='store', help='(deprecated) id or title of the game in the manifest to download')
    g1.add_argument('-covers', action='store_true', help='downloads cover images for each game')
    g1.add_argument('-backgrounds', action='store_true', help='downloads background images for each game')
    g1.add_argument('-nocleanimages', action='store_true', help='delete rather than clean old background/cover images for each game')
    g1.add_argument('-skipfiles', action='store', help='file name (or glob patterns) to NOT download', nargs='*', default=[])
    g1.add_argument('-wait', action='store', type=float,
                    help='wait this long in hours before starting', default=0.0)  # sleep in hr
    g1.add_argument('-downloadlimit', action='store', type=float,
                    help='limit downloads to this many MB (approximately)', default=None)  # sleep in hr
    g4 = g1.add_mutually_exclusive_group()  # below are mutually exclusive
    g4.add_argument('-skipos', action='store', help='skip downloading game files for operating system(s)', nargs='*', default=[])
    g4.add_argument('-os', action='extend', help="download game files only for operating system(s) (default: the operating system of this computer)", nargs='*', default=[])
    g5 = g1.add_mutually_exclusive_group()  # below are mutually exclusive
    g5.add_argument('-lang', action='extend', help="download game files only for language(s) (default: the language of your system, en if unknown)", nargs='*', default=[])
    g5.add_argument('-skiplang', action='extend', help='skip downloading game files for language(s)', nargs='*', default=[])
    g1.add_argument('-skippreallocation',action='store_true',help='do not preallocate space for files')
    g1.add_argument('-noblake3', action='store_true', help='do not record a BLAKE3 checksum for each downloaded file (needs the optional blake3 package)')
    add_common_flags(g1)



    g1 = sp1.add_parser('import', help='Import files with any matching MD5 checksums found in manifest')
    g1.add_argument('src_dir', action='store', help='source directory to import games from')
    g1.add_argument('dest_dir', action='store', help='directory to copy and name imported files to')
    g2 = g1.add_mutually_exclusive_group()  # below are mutually exclusive
    g2.add_argument('-skipos', action='store', help='skip importing game files for operating system(s)', nargs='*', default=[])
    g2.add_argument('-os', action='store', help="import game files only for operating system(s) (default: the operating system of this computer)", nargs='*', default=[])
    g3 = g1.add_mutually_exclusive_group()  # below are mutually exclusive
    g3.add_argument('-skiplang', action='store', help='skip importing game files for language(s)', nargs='*', default=[])
    g3.add_argument('-lang', action='store', help="import game files only for language(s) (default: the language of your system, en if unknown)", nargs='*', default=[])
    #Code path available but commented out and hardcoded as false due to lack of MD5s on extras.
    #g4 = g1.add_mutually_exclusive_group()
    #g4.add_argument('-skipextras', action='store_true', help='skip downloading of any GOG extra files')
    #g4.add_argument('-skipgames', action='store_true', help='skip downloading of any GOG game files (deprecated, use -skipgalaxy -skipstandalone -skipshared instead)')
    add_common_flags(g1)
    g1.add_argument('-skipgalaxy', action='store_true', help='skip downloading Galaxy installers')
    g1.add_argument('-skipstandalone', action='store_true', help='skip downloading standlone installers')
    g1.add_argument('-skipshared', action = 'store_true', help ='skip downloading installers shared between Galaxy and standalone')
    g5 = g1.add_mutually_exclusive_group()  # below are mutually exclusive
    g5.add_argument('-ids', action='store', help='id(s) or title(s) of the game in the manifest to import', nargs='*', default=[])
    g5.add_argument('-skipids', action='store', help='id(s) or title(s) of the game(s) in the manifest to NOT import', nargs='*', default=[])
    gt = g1.add_mutually_exclusive_group()  # below are mutually exclusive
    gt.add_argument('-tags', action='store', help='only the games with one of these tags of your GOG library (any of them); with -ids: the games in both', nargs='*', default=[])
    gt.add_argument('-notags', action='store_true', help='only the games that have no tag at all in your GOG library (not together with -tags)')
    g1.add_argument('-skiptags', action='store', help='skip the games with one of these tags of your GOG library', nargs='*', default=[])


    g1 = sp1.add_parser('backup', help='Perform an incremental backup to specified directory')
    g1.add_argument('src_dir', action='store', help='source directory containing gog items')
    g1.add_argument('dest_dir', action='store', help='destination directory to backup files to')
    g5 = g1.add_mutually_exclusive_group()  # below are mutually exclusive
    g5.add_argument('-ids', action='store', help='id(s) or title(s) of the game in the manifest to backup', nargs='*', default=[])
    g5.add_argument('-skipids', action='store', help='id(s) or title(s) of the game(s) in the manifest to NOT backup', nargs='*', default=[])
    gt = g1.add_mutually_exclusive_group()  # below are mutually exclusive
    gt.add_argument('-tags', action='store', help='only the games with one of these tags of your GOG library (any of them); with -ids: the games in both', nargs='*', default=[])
    gt.add_argument('-notags', action='store_true', help='only the games that have no tag at all in your GOG library (not together with -tags)')
    g1.add_argument('-skiptags', action='store', help='skip the games with one of these tags of your GOG library', nargs='*', default=[])
    g2 = g1.add_mutually_exclusive_group()  # below are mutually exclusive
    g2.add_argument('-skipos', action='store', help='skip backup of game files for operating system(s)', nargs='*', default=[])
    g2.add_argument('-os', action='store', help="backup game files only for operating system(s) (default: the operating system of this computer)", nargs='*', default=[])
    g3 = g1.add_mutually_exclusive_group()  # below are mutually exclusive
    g3.add_argument('-skiplang', action='store', help='skip backup of game files for language(s)', nargs='*', default=[])
    g3.add_argument('-lang', action='store', help="backup game files only for language(s) (default: the language of your system, en if unknown)", nargs='*', default=[] )
    g4 = g1.add_mutually_exclusive_group()
    g4.add_argument('-skipextras', action='store_true', help='skip backup of any GOG extra files')
    g4.add_argument('-skipgames', action='store_true', help='skip backup of any GOG game files')
    g1.add_argument('-skipgalaxy',action='store_true', help='skip backup of any GOG Galaxy installer files')
    g1.add_argument('-skipstandalone',action='store_true', help='skip backup of any GOG standalone installer files')
    g1.add_argument('-skipshared',action='store_true',help ='skip backup of any installers included in both the GOG Galalaxy and Standalone sets')
    add_common_flags(g1)


    g1 = sp1.add_parser('verify', help='Scan your downloaded GOG files and verify their size, MD5, and zip integrity')
    g1.add_argument('gamedir', action='store', help='directory containing games to verify', nargs='?', default=GAME_STORAGE_DIR)
    g1.add_argument('-permissivechangeclear', action='store_true', help='clear change marking for files that pass this test (default is to only clear on MD5 match) ')
    g1.add_argument('-forceverify', action='store_true', help='also verify files that are unchanged (by gogrepo) since they were last successfully verified')
    g1.add_argument('-skipmd5', action='store_true', help='do not perform MD5 check')
    g1.add_argument('-skipsize', action='store_true', help='do not perform size check')
    g1.add_argument('-skipzip', action='store_true', help='do not perform zip integrity check')
    g1.add_argument('-noblake3', action='store_true', help='do not record or compare BLAKE3 checksums (they need the optional blake3 package)')
    g7 = g1.add_mutually_exclusive_group()
    g7.add_argument('-highmemory', action='store_true', help='use in memory file to test multi-part zip files (instead of temporary file). At least 50 GB of unused memory is recommended to use this.')
    g7.add_argument('-lowtmpspace', action='store_true', help='do not test multi-part zip archives (due to not having enough space for a temporary file). Recommended if tmp file location has less than 50 GB of free space. ')
    g2 = g1.add_mutually_exclusive_group()  # below are mutually exclusive
    g2.add_argument('-delete', action='store_true', help='delete any files which fail integrity test')
    g2.add_argument('-noclean', action='store_true', help='leave any files which fail integrity test in place')
    g2.add_argument('-clean', action='store_true', help='(deprecated) This is now the default behaviour and this option is provided only to maintain backwards compatibility with existings scripts')
    g3 = g1.add_mutually_exclusive_group()  # below are mutually exclusive
    g3.add_argument('-ids', action='store', help='id(s) or title(s) of the game in the manifest to verify', nargs='*', default=[])
    g3.add_argument('-skipids', action='store', help='id(s) or title(s) of the game[s] in the manifest to NOT verify', nargs='*', default=[])
    gt = g1.add_mutually_exclusive_group()  # below are mutually exclusive
    gt.add_argument('-tags', action='store', help='only the games with one of these tags of your GOG library (any of them); with -ids: the games in both', nargs='*', default=[])
    gt.add_argument('-notags', action='store_true', help='only the games that have no tag at all in your GOG library (not together with -tags)')
    g1.add_argument('-skiptags', action='store', help='skip the games with one of these tags of your GOG library', nargs='*', default=[])
    g3.add_argument('-id', action='store', help='(deprecated) id or title of the game in the manifest to verify')
    g1.add_argument('-skipfiles', action='store', help='file name (or glob patterns) to NOT verify', nargs='*', default=[])
    g4 = g1.add_mutually_exclusive_group()  # below are mutually exclusive
    g4.add_argument('-skipos', action='store', help='skip verification of game files for operating system(s)', nargs='*', default=[])
    g4.add_argument('-os', action='store', help="verify game files only for operating system(s) (default: the operating system of this computer)", nargs='*', default=[])
    g5 = g1.add_mutually_exclusive_group()  # below are mutually exclusive
    g5.add_argument('-skiplang', action='store', help='skip verification of game files for language(s)', nargs='*', default=[])
    g5.add_argument('-lang', action='store', help="verify game files only for language(s) (default: the language of your system, en if unknown)", nargs='*', default=[])
    g6 = g1.add_mutually_exclusive_group()
    g6.add_argument('-skipextras', action='store_true', help='skip verification of any GOG extra files')
    g6.add_argument('-skipgames', action='store_true', help='skip verification of any GOG game files')
    g1.add_argument('-skipgalaxy',action='store_true', help='skip verification of any GOG Galaxy installer files')
    g1.add_argument('-skipstandalone',action='store_true', help='skip verification of any GOG standalone installer files')
    g1.add_argument('-skipshared',action='store_true',help ='skip verification of any installers included in both the GOG Galalaxy and Standalone sets')

    add_common_flags(g1)


    g1 = sp1.add_parser('list', help='List the games in your manifest, or search them by words; shows the titles and ids to use with -ids')
    g1.add_argument('words', action='store', nargs='*', default=[], help='words to look for in the id, title and name of the games (all of them must be found, in any order); without words all games are listed. Put the words before the options: an option like -os takes everything after it as its values')
    g4 = g1.add_mutually_exclusive_group()  # below are mutually exclusive
    g4.add_argument('-skipos', action='store', help='leave out games that only have files for operating system(s)', nargs='*', default=[])
    g4.add_argument('-os', action='store', help='only games that have files for operating system(s) (default: all)', nargs='*', default=[])
    g5 = g1.add_mutually_exclusive_group()  # below are mutually exclusive
    g5.add_argument('-skiplang', action='store', help='leave out games that only have files for language(s)', nargs='*', default=[])
    g5.add_argument('-lang', action='store', help='only games that have files for language(s) (default: all)', nargs='*', default=[])
    gt = g1.add_mutually_exclusive_group()  # below are mutually exclusive
    gt.add_argument('-tags', action='store', help='only the games with one of these tags of your GOG library (any of them); movies with the tag are listed too', nargs='*', default=[])
    gt.add_argument('-notags', action='store_true', help='only the games that have no tag at all in your GOG library (not together with -tags)')
    g1.add_argument('-skiptags', action='store', help='leave out the games with one of these tags of your GOG library', nargs='*', default=[])
    g1.add_argument('-format', action='store', choices=['table', 'ids'], default='table', help='table (default), or ids: only the title of each game, one per line, for scripts')
    add_common_flags(g1)

    g1 = sp1.add_parser('export', help='Write the manifest as a spreadsheet (CSV file), one row per file, to see what your library contains')
    g1.add_argument('-output', action='store', default='gog-library.csv', help='file to write (default: gog-library.csv)')
    g1.add_argument('-savedir', action='store', default=None, help='also check which of the files exist in this game directory (adds an "on disk" column)')
    g1.add_argument('-delimiter', action='store', default=None, help="column separator; default is ';' for most languages (what their Excel expects) and ',' for English, Japanese, Chinese, Korean, Thai and Hebrew")
    add_common_flags(g1)

    g1 = sp1.add_parser('wishlist', help='Save your GOG wishlist (titles, store links, optionally prices) and show what changed since the last run')
    g1.add_argument('-output', action='store', default=WISHLIST_FILENAME, help='file to save the wishlist to, and to compare with the next time (default: %s)' % WISHLIST_FILENAME)
    g1.add_argument('-csv', action='store', nargs='?', const=WISHLIST_CSV_FILENAME, default=None, metavar='FILE', help='also write the wishlist as a spreadsheet (CSV file) to this file (default file name: %s)' % WISHLIST_CSV_FILENAME)
    g1.add_argument('-prices', action='store_true', help='also fetch the price of every game (one more request per game)')
    g1.add_argument('-country', action='store', default=None, help='two-letter country code the prices are for, like DE, GB or US (default: US)')
    g1.add_argument('-currency', action='store', default=None, help='currency to show when GOG gives several for the country, like EUR (default: the first one)')
    g1.add_argument('-delimiter', action='store', default=None, help="column separator of the CSV file; default is ';' for most languages (what their Excel expects) and ',' for English, Japanese, Chinese, Korean, Thai and Hebrew")
    add_common_flags(g1)

    g1 = sp1.add_parser('clean', help='Clean up your games directory: move files not known by the manifest to !orphaned (default), remove unfinished downloads (-partials, -provisional) or permanently delete from !orphaned (-trash)')
    g1.add_argument('gamedir', action='store', help='root directory containing gog games to be cleaned')
    g1.add_argument('-dryrun', action='store_true', help='do not move or delete anything, only display what would be done')
    g1.add_argument('-orphans', action='store_true', help='move files and folders that are not in the manifest to !orphaned (the default when no other stage is given; cannot be combined with -trash)')
    g1.add_argument('-partials', action='store_true', help='permanently delete the unfinished downloads in !downloading (not the finished files waiting in !downloading/!provisional)')
    g1.add_argument('-provisional', action='store_true', help='permanently delete the finished files that wait in !downloading/!provisional to be moved into place; the next download would fetch them again')
    g1.add_argument('-trash', action='store_true', help='permanently delete orphaned files from !orphaned (only strict duplicates of game files, matching size and MD5, unless -installers, -images, -folders or -relaxed say more); run it as a separate step after -orphans, never together with it')
    g1.add_argument('-installers', action='store_true', help='with -trash: also delete file types used as installers even if they are not duplicates')
    g1.add_argument('-images', action='store_true', help='with -trash: also delete !images subfolders that have a corresponding !images subfolder (with -relaxed no corresponding game is needed)')
    g1.add_argument('-folders', action='store_true', help='with -trash: also delete orphaned game folders that have a corresponding game folder (with -relaxed no corresponding game folder is needed)')
    g1.add_argument('-relaxed', action='store_true', help='with -trash: be more relaxed, files are not verified as true matches before deleting; may affect -images and -folders')
    g1.add_argument('-all', action='store_true', help='with -trash: delete EVERYTHING in !orphaned (loose files, folders, subfolders), not only duplicates; asks first (shows what will be deleted); cannot be combined with -installers, -images, -folders or -relaxed')
    g1.add_argument('-yes', action='store_true', help='with -trash -all: do not ask for confirmation. Needed when there is no terminal to ask on (scheduled tasks); leave it off otherwise')
    add_common_flags(g1)

    g1 = sp1.add_parser('clear_partial_downloads', help='(Deprecated, use: clean -partials) Permanently remove all partially downloaded files from your game directory')
    g1.add_argument('gamedir', action='store', help='root directory containing gog games')
    g1.add_argument('-dryrun', action='store_true', help='do not delete anything, only display what would be cleaned')
    add_common_flags(g1)


    g1 = sp1.add_parser('trash', help='(Deprecated, use: clean -trash) Permanently remove orphaned files in your game directory (removes only strict (matching file size and MD5 hash) duplicates of game files unless other parameters are set)')
    g1.add_argument('gamedir', action='store', help='root directory containing gog games')
    g1.add_argument('-dryrun', action='store_true', help='do not move files, only display what would be trashed')

    g1.add_argument('-installersonly', action='store_true', help='(Deprecated) Currently an alias for -installers')
    g1.add_argument('-folders', action='store_true', help='also deletes orphaned game folders (other options are permitted but redundant) that have a corresponding game folder. If -relaxed a corresponding game folder is not required.')
    g1.add_argument('-installers', action='store_true', help='also delete file types used as installers even if they are not duplicates.')
    g1.add_argument('-images', action='store_true', help='also delete !images subfolders that have a corresponding !images subfolder. If -relaxed a corresponding game is not required.' )
    g1.add_argument('-relaxed', action='store_true', help = 'more relaxed about what to delete. Does not verify an existing file is a true match before deleting. May effect other parameters, as detailed by them.')
    add_common_flags(g1)

    g1 = sp1.add_parser('selfupdate', help='Check on GitHub whether a newer release of this program exists. Only looks: nothing is downloaded or installed')
    g1.add_argument('-check', action='store_true', help='only check (this is all the command does for now, so it is also what happens without this switch)')
    add_common_flags(g1)

    g1 = sp1.add_parser('diagnostics', help='Outputs diagnostic data for script maintenance & reports, only fully works if data is properly generated by appropriate update')
    g1.add_argument('-verbose', action='store_true', help = 'Outputs additional data that is not usually useful ( eg things behaving in a way that is expecteced if not optimal )')

    add_common_flags(g1)


    g1 = p1.add_argument_group('other')
    g1.add_argument('-h', '--help', action='help', help='show help message and exit')
    g1.add_argument('-v', '--version', action='version', help='show version number and exit',
                    version="%s (version %s)" % (__appname__, __version__))

    return p1, sp1


# ---------------------------------------------------------------------------------------------
# Config file: defaults for the command-line flags, and creating the file
# ---------------------------------------------------------------------------------------------
CONFIG_NOT_ALLOWED = (('login', 'username'), ('login', 'password'), ('list', 'words'))   # never read from the file (a password does not belong there)
CONFIG_BOOLEAN_WORDS = {'true': True, 'yes': True, 'on': True, '1': True, 'false': False, 'no': False, 'off': False, '0': False}


def _is_switch(action):
    return isinstance(action, (argparse._StoreTrueAction, argparse._StoreFalseAction))


def _is_list(action):
    return action.nargs in ('*', '+')


def config_options(subparser, command):
    """The actions of a command that can be set in the config file."""
    return [a for a in subparser._actions
            if not isinstance(a, (argparse._HelpAction, argparse._VersionAction)) and (command, a.dest) not in CONFIG_NOT_ALLOWED]


def parse_flag_value(action, text):
    """The value a config entry gives to a flag, or None if the entry says nothing (empty, or a switch set to false).
    Raises ValueError (with the reason) if the text cannot be used."""
    text = text.strip()
    if not text:
        return None
    if _is_switch(action):
        word = text.lower()
        if word not in CONFIG_BOOLEAN_WORDS:
            raise ValueError('%r is not yes or no (use true/false, yes/no, on/off or 1/0)' % text)
        return action.const if CONFIG_BOOLEAN_WORDS[word] else None
    if _is_list(action):
        items = text.split('\n') if '\n' in text else text.split(',')     # one item per line, or separated by commas
        return [item.strip() for item in items if item.strip()] or None
    convert = action.type or str
    try:
        value = convert(text)
    except (ValueError, TypeError):
        raise ValueError('%r is not %s' % (text, 'a number' if convert is float else 'a whole number' if convert is int else 'valid'))
    if action.choices and value not in action.choices:
        raise ValueError('%r is not one of: %s' % (text, ', '.join(str(c) for c in action.choices)))
    return value


def _explicit_dests(argv, build):
    """The names of the options and arguments that were really typed on the command line (not their defaults).
    Parses the line once more with a parser that has no defaults and whose arguments are all optional."""
    probe, probe_commands = build()
    for sub in probe_commands.choices.values():
        for action in sub._actions:
            if isinstance(action, (argparse._HelpAction, argparse._VersionAction)):
                continue
            if not action.option_strings and action.nargs is None:       # a required argument: may be left out (the config can fill it in)
                action.nargs, action.required = '?', False
            action.default = argparse.SUPPRESS
    return vars(probe.parse_args(argv[1:]))


def apply_config_flags(parser, commands, config, argv, path=None, build=None):
    """Makes the entries of the config file the defaults of the flags of the command being run. A flag typed on the command
    line always wins over the config file; so does a mutually exclusive partner of such a flag (config 'os' is dropped when
    -skipos is typed). Returns (notes, problems): what was set, and messages about entries that were ignored.
    Raises ConfigError for an entry that cannot be used."""
    path = path or user_config_path()
    explicit = _explicit_dests(argv, build or build_parser)
    command = explicit.get('command')
    problems, notes = [], []
    for section in config.sections():
        if section not in ('settings', 'languages', 'common') and section not in commands.choices:
            problems.append("config file %s: [%s] is not a command, ignored (sections: settings, languages, common, %s)"
                            % (path, section, ', '.join(commands.choices)))
    if command not in commands.choices:
        return notes, problems
    sub = commands.choices[command]
    options = config_options(sub, command)
    known = set(a.dest for a in options)
    everywhere = set(a.dest for name, other in commands.choices.items() for a in config_options(other, name))
    if config.has_section('common'):
        for key in config.options('common'):
            if key not in everywhere:       # [common] applies to the commands that have the option; the others ignore it
                problems.append("config file %s: [common] has no option '%s' (no command has it), ignored" % (path, key))
    if config.has_section(command):
        for key in config.options(command):
            if key not in known:
                problems.append("config file %s: [%s] has no option '%s' for the command %s, ignored" % (path, command, key, command))
    # a flag typed on the command line also switches off the config entries of the flags it excludes
    blocked = set(explicit)
    for group in sub._mutually_exclusive_groups:
        dests = set(a.dest for a in group._group_actions)
        if dests & blocked:
            blocked |= dests
    chosen = []
    for action in options:
        if action.dest in blocked:
            continue
        text = None
        for section in ('common', command):          # the command's own section beats [common]
            if config.has_option(section, action.dest) and config.get(section, action.dest).strip():
                text = config.get(section, action.dest)
                where = section
        if text is None:
            continue
        try:
            value = parse_flag_value(action, text)
        except ValueError as e:
            raise ConfigError('config file %s: [%s] %s = %s: %s%s' % (path, where, action.dest, text.strip(), e,
                                                                    ' (for the command %s)' % command if where == 'common' else ''))
        if value is not None:
            chosen.append((action, value, where))
    for group in sub._mutually_exclusive_groups:
        members = [c for c in chosen if c[0] in group._group_actions]
        if any(where == command for action, value, where in members):
            # an entry in the command's own section replaces the [common] entries of the options it excludes
            chosen = [c for c in chosen if not any(c is m and m[2] == 'common' for m in members)]
            members = [m for m in members if m[2] == command]
        if len(members) > 1:
            raise ConfigError('config file %s: [%s] %s cannot be used together (they exclude each other)'
                              % (path, command, ' and '.join(m[0].dest for m in members)))
    for action, value, where in chosen:
        if not action.option_strings:                # a required argument that the config file can fill in
            action.nargs, action.required = '?', False
        elif value == action.default:
            continue                                 # says what the program does anyway: nothing to report
        action.default = list(value) if isinstance(value, list) else value
        notes.append('%s=%s' % (action.dest, ','.join(value) if isinstance(value, list) else value))
    return notes, problems


# Short descriptions for the generated config file: (the commands it is for, or None for all of them, the options and their texts).
# Options that belong together share one comment; a comment is written once, where the option first appears, and the same option in
# later sections is listed without it. An option whose meaning differs between commands has an entry for each meaning.
CONFIG_NOTES = [
    (None, (('nolog', 'do not write the log file gogrepo.log'),
            ('debug', 'include debug messages'))),
    (None, (('manifestformat', 'format the manifest is saved in: json (fast, readable in a text editor) or legacy (the original '
                               'format, for other gogrepo versions); both can always be read'),)),
    (None, (('usebackup', 'if the manifest is missing or damaged and its backup copy exists, use the backup without asking (for scheduled '
                          'runs, which cannot be asked and would otherwise stop)'),)),
    (None, (('browser', 'sign in with a web browser instead of typing a user name and password here (use it when GOG shows a '
                        'captcha); you paste the address the browser ends up on'),)),
    (None, (('resumemode', 'how to handle resuming if necessary'),)),
    (None, (('strictverify', "clear 'verified' marks unless the MD5 matches"),
            ('strictdupe', 'missing MD5s only match other missing MD5s, not any value (instead of comparing only the file size)'))),
    (None, (('lenientdownloadsupdate', 'if size and name match but only the update time changed and MD5s are missing or '
                                       'different, do not mark installers for update'),
            ('strictextrasupdate', 'same situation, but do mark extras for update'))),
    (None, (('md5xmls', 'also download the MD5 XML files to !md5_xmls'),
            ('nochangelogs', 'do not save changelogs'))),
    (None, (('os', 'operating systems to include (default: the one of this computer; for list: all)'),
            ('skipos', 'operating systems to skip'))),
    (None, (('lang', 'game languages to include (default: the language of your system, en if unknown; for list: all)'),
            ('skiplang', 'game languages to skip'))),
    (None, (('skiphidden', 'skip games marked as hidden'),)),
    (('update',), (('installers', 'installer type to use (deprecated)'),)),
    (None, (('standard', 'new and updated games only (default unless ids are given)'),
            ('skipknown', 'skip games already in the manifest'),
            ('updateonly', 'only games marked with the update tag'),
            ('full', 'all games of your account (default if ids are given)'))),
    (None, (('ids', 'games to include, by id or title'),
            ('skipids', 'games to skip, by id or title'))),
    (None, (('tags', 'only games with one of these tags of your GOG library (update stores the tags in the manifest)'),
            ('skiptags', 'skip games with one of these tags'),
            ('notags', 'only games that have no tag at all (not together with tags)'))),
    (None, (('wait', 'wait this many hours before starting'),)),
    (None, (('diagnostic', 'probe GOG more thoroughly for the diagnostics command (slower, more warnings)'),)),
    (None, (('savedir', 'folder the games are saved in (export: also checks which files exist there and adds an "on disk" column)'),)),
    (None, (('dryrun', 'only show what would be done: no files are downloaded or moved'),)),
    (None, (('skipgalaxy', 'skip Galaxy installers (deprecated for download)'),
            ('skipstandalone', 'skip standalone installers (deprecated for download)'),
            ('skipshared', 'skip installers shared by Galaxy and standalone (deprecated for download)'),
            ('skipextras', 'skip extra files'),
            ('skipgames', 'skip all game files (deprecated for download: use the three above)'))),
    (None, (('id', '(deprecated) one game by id or title: use ids'),)),
    (None, (('covers', 'download cover images'),
            ('backgrounds', 'download background images'),
            ('nocleanimages', 'delete old cover and background images instead of cleaning them'))),
    (None, (('skipfiles', 'file names or glob patterns to skip'),)),
    (None, (('downloadlimit', 'limit downloads to about this many MB'),
            ('skippreallocation', 'do not preallocate space for files'))),
    (('wishlist',), (('csv', 'also write the wishlist as a spreadsheet (CSV file) to this file (gog-wishlist.csv if no file name is given)'),
                     ('prices', 'also fetch the price of every game'),
                     ('country', 'two-letter country code the prices are for (default US)'),
                     ('currency', 'currency to show when GOG gives several for the country, like EUR'))),
    (('import',), (('src_dir', 'folder to import games from'),
                   ('dest_dir', 'folder to copy and name the imported files to'))),
    (('backup',), (('src_dir', 'folder containing the GOG items to back up'),
                   ('dest_dir', 'folder to back the files up to'))),
    (None, (('gamedir', 'root folder containing the GOG games'),)),
    (None, (('permissivechangeclear', 'clear the change mark of files that pass the test (default: only when the MD5 matches)'),
            ('forceverify', 'also verify files unchanged since their last successful verification'))),
    (None, (('skipmd5', 'do not check the MD5'),
            ('skipsize', 'do not check the size'),
            ('skipzip', 'do not check zip integrity'),
            ('noblake3', 'do not record or compare BLAKE3 checksums (optional blake3 package)'))),
    (None, (('highmemory', 'test multi-part zips in memory instead of a temporary file (at least 50 GB of unused memory advised)'),
            ('lowtmpspace', 'do not test multi-part zips (advised when the temp location has less than 50 GB free)'))),
    (None, (('delete', 'delete files that fail the integrity test'),
            ('noclean', 'leave files that fail the test in place'),
            ('clean', '(deprecated) now the default'))),
    (None, (('output', 'file to write'),
            ('delimiter', "column separator (default ';'; ',' for English, Japanese, Chinese, Korean, Thai and Hebrew)"))),
    (('selfupdate',), (('check', 'only check whether a newer release exists; nothing is downloaded or installed (the only thing the command does)'),)),
    (('update',), (('movies', 'also put the GOG movies into the manifest (opt-in; without it an update leaves the movies of the manifest as they are)'),
                   ('moviequality', 'the video variants of a movie to take: best, all, a quality (1080p), max:<quality> (max:1080p) or a list in order of preference (1080p,720p)'))),
    (('clean',), (('orphans', 'move files and folders not in the manifest to !orphaned (default when no other stage is given; not together with trash)'),
                  ('partials', 'delete the unfinished downloads in !downloading'),
                  ('provisional', 'delete the finished files waiting in !downloading/!provisional'),
                  ('trash', 'delete orphaned files from !orphaned for good (a separate step, not together with orphans)'))),
    (('clean',), (('all', 'with trash: delete everything in !orphaned (asks first); not together with installers, images, folders or relaxed'),
                  ('yes', 'with trash and all: do not ask first (for unattended runs; leave off in a config file you also use by hand)'))),
    (('clean',), (('installers', 'with trash: also delete file types used as installers even if they are not duplicates'),)),
    (('clean',), (('folders', 'with trash: also delete orphaned game folders that have a corresponding game folder'),
                  ('images', 'with trash: also delete !images subfolders that have a corresponding !images subfolder'),
                  ('relaxed', 'with trash: be more relaxed: no corresponding folder is needed and files are not verified as true '
                              'matches before deleting'))),
    (('trash',), (('installers', 'also delete file types used as installers even if they are not duplicates'),)),
    (None, (('installersonly', '(deprecated) alias for installers'),)),
    (('trash',), (('folders', 'also delete orphaned game folders that have a corresponding game folder'),
                  ('images', 'also delete !images subfolders that have a corresponding !images subfolder'),
                  ('relaxed', 'be more relaxed: no corresponding folder is needed and files are not verified as true matches before '
                              'deleting'))),
    (None, (('format', 'how list shows the games: a table, or just the title of each one per line'),)),
    (None, (('verbose', 'output additional data that is usually not useful'),)),
]


def _option_kind(action):
    """What an option is, as far as a config entry is concerned: a yes/no switch, a list, or a single value (with its type, the
    values it allows and, for an option, its default). Whether it is typed as an option or as an argument, and how argparse
    stores it, does not matter."""
    if _is_switch(action):
        return ('switch', action.const, action.default)
    if _is_list(action):
        return ('list',)
    default = repr(action.default) if action.option_strings and action.default is not None else None
    return ('value', action.type, tuple(action.choices or ()), default)


def shared_options(commands):
    """{option: [commands that have it]} for the options that the generated file lists once, in [common]: options that two or
    more commands have, that are of the same kind (type, values, default) and that mean the same thing in each (the same
    note in CONFIG_NOTES). An option that means something else in another command (installers, src_dir, dest_dir) stays in the
    sections of its commands."""
    seen = {}
    for command, sub in commands.choices.items():
        for action in config_options(sub, command):
            seen.setdefault(action.dest, []).append((command, action))
    shared = {}
    for dest, occurrences in seen.items():
        if len(occurrences) < 2:
            continue
        notes, kinds = set(), set()
        for command, action in occurrences:
            found = _note_for(command, dest)
            notes.add(found[0] if found else ('help', dest, action.help))
            kinds.add(_option_kind(action))
        if len(notes) == 1 and len(kinds) == 1:
            shared[dest] = [command for command, action in occurrences]
    return shared


def _wrapped_comment(text):
    return textwrap.fill(text, width=100, initial_indent='; ', subsequent_indent=';   ')


def _template_value(action):
    if not action.option_strings or _is_switch(action) or _is_list(action) or action.default is None:
        return 'false' if _is_switch(action) else ''
    return str(action.default)


def _note_for(section, dest):
    """(entry number, the texts of that entry) for an option in a section, or None if there is no note for it."""
    for number, (commands, members) in enumerate(CONFIG_NOTES):
        if (commands is None or section in commands) and dest in [m[0] for m in members]:
            return number, members
    return None


def _first_sentence(text):
    text = ' '.join((text or '').split())
    return re.split(r'(?<=[a-z\)])\. ', text)[0].rstrip('.')


def _section_lines(section, actions, explained, note_sections=None):
    """The lines of one section: related options together under one comment, options explained earlier without a comment.
    `explained` is shared by all sections (what has been explained already). `note_sections` says, for the options of [common],
    which command's note to use."""
    by_dest = dict((a.dest, a) for a in actions)
    lines, written = [], set()
    for action in actions:
        if action.dest in written:
            continue
        found = _note_for((note_sections or {}).get(action.dest, section), action.dest)
        if found:
            number, members = found
            group = [(d, t) for d, t in members if d in by_dest and d not in written]
        else:
            number = ('help', action.dest, action.help)       # no note for this option: the original help text, shortened
            group = [(action.dest, _first_sentence(action.help))]
        new = [(d, t) for d, t in group if (number, d) not in explained]
        if new:
            texts = []
            for d, t in new:
                choices = by_dest[d].choices
                if choices and not all(str(c) in t for c in choices):
                    t += ' [%s]' % '|'.join(str(c) for c in choices)
                texts.append(t)
            # one option: "name: text"; several that belong together: "name: text; name: text" (each part says whose it is)
            lines.append(_wrapped_comment('; '.join('%s: %s' % (d, t) for (d, _), t in zip(new, texts))))
        for d, t in group:
            lines.append('%s = %s' % (d, _template_value(by_dest[d])))
            written.add(d)
            explained.add((number, d))
    return lines


def default_config_text(commands):
    """The text of a new config file: every setting with its default, every option of every command, briefly explained."""
    lines = [_wrapped_comment(text) for text in (
        'gogrepo_delta settings and default options. Delete this file to get a fresh one; the values below are the built-in '
        'defaults.',
        '[common] holds the options that several commands have (os, lang, ids, dryrun, ...): set one there and it counts for every '
        'command that has it. A [command] section holds the options only that command has; it may also repeat an option from '
        '[common] to change it for that command alone.',
        'Order of precedence: typed on the command line, then the [command] section, then [common], then the built-in default. '
        'An empty value means "not set". An entry for os, lang or ids counts as typed. Passwords are never read from here.',
        'Yes/no options: true/false (true = as if typed; a typed option cannot switch it off, so set it to false here). '
        'Lists (os, lang, ids, ...): separate the entries with commas (not with spaces or semicolons), or write one per line, '
        'indented. Folders: give all folders of a command here, or none.',
        'Lower case: write the section names ([common], [update], ...) and the values of os and lang (windows, linux, mac; en, de, '
        '...) in lower case; option names may be written in any case.',
        'Comments go on their own line, never after a value.')]
    lines += ['', '[settings]']
    for keys, text in SETTING_GROUPS:
        lines.append(_wrapped_comment(text))
        for key in keys:
            kind, default = SETTING_KEYS[key][1], SETTING_KEYS[key][2]
            lines.append('%s = %s' % (key, format_setting(kind, default)))
    lines += ['', '[languages]', _wrapped_comment(
        'Extra languages that GOG offers and the program does not know (the warning at the end of update names them): "code = name", the name exactly as GOG sends it. '
        'The code is what you type for -lang: 1 to 16 lower-case letters, digits or _, not a built-in code.'), '; xx = Klingon']
    explained = set()
    shared = shared_options(commands)
    common, first_command = [], {}
    for command, sub in commands.choices.items():
        for action in config_options(sub, command):
            if action.dest in shared and action.dest not in first_command:
                first_command[action.dest] = command
                common.append(action)
    lines += ['', '[common]'] + _section_lines('common', common, explained, first_command)
    for command, sub in commands.choices.items():
        options = [a for a in config_options(sub, command) if a.dest not in shared]
        if options:          # a command that has nothing of its own gets no section; its options are in [common]
            lines += ['', '[%s]' % command] + _section_lines(command, options, explained)
    return '\n'.join(lines) + '\n'


def ensure_config_file():
    """Creates the config file, from scratch, if there is none. Returns True if it was created."""
    path = user_config_path()
    if os.path.exists(path):
        return False
    text = default_config_text(build_parser()[1])
    previous = consoleHandler.setStream(sys.stderr)       # not on stdout: the command that follows may write a list there
    try:
        try:
            atomic_write_text(path, lambda w: w.write(text))
        except OSError as e:
            warn('no config file %s found and a new one could not be written (%s); the built-in defaults are used', path, e)
            return False
        info('no config file found: created %s with all settings and options at their defaults (edit it to change them)', path)
        return True
    finally:
        consoleHandler.setStream(previous)



def version_line():
    """The first line of a run in the log: the version of the program, and the Python and system it ran on."""
    return '%s version %s (Python %s, %s)' % (__appname__, __version__, platform.python_version(), platform.platform())


def _asks_for_help_or_version(argv):
    return any(a in ('-h', '--help', '-v', '--version') for a in argv[1:])


def exit_if_config_error(argv):
    """Stops the program (exit status 1, the message on stderr) if the config file could not be used when the module was loaded. Help and version never
    depend on the config file. Called first thing when the program starts, before anything else is done (0.5.103: it used to happen while importing)."""
    if CONFIG_ERROR is not None and not _asks_for_help_or_version(argv):
        sys.stderr.write('error: %s\n' % CONFIG_ERROR)
        raise SystemExit(1)


def process_argv(argv):
    exit_if_config_error(argv)
    p1, sp1 = build_parser()
    config_notes, config_problems = [], []
    if not _asks_for_help_or_version(argv):     # help and version never depend on the config file
        try:
            config = read_user_config()
            if config is not None and config.sections():
                config_notes, config_problems = apply_config_flags(p1, sp1, config, argv)
        except ConfigError as e:
            error('error: %s', e)
            raise SystemExit(1)

    # parse the given argv.  raises SystemExit on error
    args = p1.parse_args(argv[1:])

    if not args.nolog:
        rootLogger.addHandler(loggingHandler)
        # The first line of the run in the log file (not on the console): which version of the program wrote it.
        loggingHandler.handle(rootLogger.makeRecord(rootLogger.name, logging.INFO, __file__, 0, version_line(), (), None))

    if not args.debug:
        rootLogger.setLevel(logging.INFO)

    for problem in config_problems:
        warn(problem)
    if config_notes:
        info('defaults from the config file %s: %s', user_config_path(), ', '.join(config_notes))

    if args.command in ('update', 'download', 'backup', 'import', 'verify', 'list'):
        validate_lang_and_os(args)

    if args.command == 'update':
        try:
            parse_movie_quality(args.moviequality)
        except ValueError as e:
            sp1.choices['update'].error(str(e))

    if args.command == 'clean':
        problem = clean_option_problem(args)
        if problem:
            sp1.choices['clean'].error(problem)      # prints the usage of clean and the message, exits with status 2

    return args

# --------
# Commands
# --------
def galaxy_auth_args():
    """Query string of GOG's Galaxy sign-in page. Used by the automatic login and by -browser."""
    return {'client_id': GOG_CLIENT_ID, 'redirect_uri': GOG_GALAXY_REDIRECT_URL + '?origin=client', 'response_type': 'code', 'layout': 'client2'}

def galaxy_auth_url():
    """The full address of GOG's sign-in page, to open in a browser. Builds the address only, no request is made."""
    return requests.Request('GET', GOG_AUTH_URL, params=galaxy_auth_args()).prepare().url

def login_form_has_captcha(login_form):
    """True if GOG's login form (an element tree node) asks for a captcha, in either form it has been seen in:
    the Google reCAPTCHA box, or the captcha field list (newer login page)."""
    return (len(login_form.findall('.//div[@class="g-recaptcha form__recaptcha"]')) > 0
            or len(login_form.findall('.//ol[@class="form__fieldset form__fieldset--captcha"]')) > 0)

def login_code_from_url(url):
    """The code= value of the address a browser ends up on after signing in (.../on_login_success?...&code=...),
    or None if there is none."""
    try:
        codes = parse_qs(urlparse(url.strip()).query).get('code')
    except (AttributeError, ValueError):
        return None
    return codes[0] if codes and codes[0] else None

def ask_for_signed_in_url():
    """Asks for the address of the page the browser ended up on after signing in. Returns the login code or None."""
    try:
        inputUrl = input("Signed In URL: ")
    except EOFError:
        error("There is no terminal to type the address into. Run the login command in a terminal.")
        return None
    login_code = login_code_from_url(inputUrl)
    if login_code is None:
        error("Could not parse entered URL (it must contain code=..., like https://embed.gog.com/on_login_success?origin=client&code=...). Try again later or report to the maintainer")
    return login_code

def browser_login():
    """Sign-in in a web browser (used when -browser is given): no password is typed into this program, so a captcha,
    changed login page or any other sign-in method GOG offers on its web page is handled by the browser.
    Returns the login code, or None."""
    auth_url = galaxy_auth_url()
    info("Browser login: you sign in on GOG's own page, this program never sees your password.")
    try:
        opened = webbrowser.open(auth_url)
    except Exception:
        opened = False
    if opened:
        info("Your browser should open now. If it did not, open this address yourself:")
    else:
        info("Could not open a browser automatically. Open this address in a browser yourself:")
    info(auth_url)
    info("Sign in there. Afterwards the browser ends up on an address that starts with " + GOG_GALAXY_REDIRECT_URL + " (the page may look empty or show an error, that is fine).")
    info("Copy the complete address from the browser's address bar and paste it below.")
    return ask_for_signed_in_url()

def _login_with_password(loginSession, token_data):
    """The automatic login: user name and password (and the two-step code if GOG asks for it).
    Returns the login code, or None if the login did not work (the reason has been logged).
    If GOG asks for a captcha, the person signs in with a browser and pastes the address."""
    # fetch the auth url
    info("attempting Galaxy login as '{}' ...".format(token_data['user']))

    page_response = request(loginSession,GOG_AUTH_URL,args=galaxy_auth_args())
    # fetch the login token
    etree = html5lib.parse(page_response.text, namespaceHTMLElements=False)
    # Bail if we find a request for a reCAPTCHA *in the login form*
    loginForm = etree.find('.//form[@name="login"]')
    if (loginForm is None) or login_form_has_captcha(loginForm):
        if loginForm is None:
            error("Could not locate login form on login page to test for reCAPTCHA, please contact the maintainer. In the meantime use a browser (Firefox recommended) to sign in at the below url and then copy & paste the full URL")
        else:
            error("gog is asking for a reCAPTCHA :(  Please use a browser (Firefox recommended) to sign in at the below url and then copy & paste the full URL")
        error(page_response.url)
        error("(or run the login command again with -browser to have the page opened for you)")
        token_data['login_code'] = ask_for_signed_in_url()
        if not token_data['login_code']:
            return None
    for elm in etree.findall('.//input'):
        if elm.attrib.get('id') == 'login__token':
            token_data['login_token'] = elm.attrib['value']
            break

    if not token_data['login_code']:

        # perform login and capture two-step token if required
        page_response = request(loginSession,GOG_LOGIN_URL, data={'login[username]': token_data['user'],
                                                   'login[password]': token_data['passwd'],
                                                   'login[login]': '',
                                                   'login[_token]': token_data['login_token']})
        etree = html5lib.parse(page_response.text, namespaceHTMLElements=False)
        if 'totp' in page_response.url:
            token_data['totp_url'] = page_response.url
            for elm in etree.findall('.//input'):
                if elm.attrib['id'] == 'two_factor_totp_authentication__token':
                    token_data['totp_token'] = elm.attrib['value']
                    break
        elif 'two_step' in page_response.url:
            token_data['two_step_url'] = page_response.url
            for elm in etree.findall('.//input'):
                if elm.attrib['id'] == 'second_step_authentication__token':
                    token_data['two_step_token'] = elm.attrib['value']
                    break
        elif 'on_login_success' in page_response.url:
            parsed = urlparse(page_response.url)
            query_parsed = parse_qs(parsed.query)
            token_data['login_code'] = query_parsed['code']


        # perform two-step if needed
        if token_data['totp_url'] is not None:
            token_data['totp_security_code'] = input("enter Authenticator security code: ")

            # Send the security code back to GOG
            page_response= request(loginSession,token_data['totp_url'],
                         data={'two_factor_totp_authentication[token][letter_1]': token_data['totp_security_code'][0],
                               'two_factor_totp_authentication[token][letter_2]': token_data['totp_security_code'][1],
                               'two_factor_totp_authentication[token][letter_3]': token_data['totp_security_code'][2],
                               'two_factor_totp_authentication[token][letter_4]': token_data['totp_security_code'][3],
                               'two_factor_totp_authentication[token][letter_5]': token_data['totp_security_code'][4],
                               'two_factor_totp_authentication[token][letter_6]': token_data['totp_security_code'][5],
                               'two_factor_totp_authentication[send]': "",
                               'two_factor_totp_authentication[_token]': token_data['totp_token']})
            if 'on_login_success' in page_response.url:
                parsed = urlparse(page_response.url)
                query_parsed = parse_qs(parsed.query)
                token_data['login_code'] = query_parsed['code']

        elif token_data['two_step_url'] is not None:
            token_data['two_step_security_code'] = input("enter two-step security code: ")

            # Send the security code back to GOG
            page_response= request(loginSession,token_data['two_step_url'],
                         data={'second_step_authentication[token][letter_1]': token_data['two_step_security_code'][0],
                               'second_step_authentication[token][letter_2]': token_data['two_step_security_code'][1],
                               'second_step_authentication[token][letter_3]': token_data['two_step_security_code'][2],
                               'second_step_authentication[token][letter_4]': token_data['two_step_security_code'][3],
                               'second_step_authentication[send]': "",
                               'second_step_authentication[_token]': token_data['two_step_token']})
            if 'on_login_success' in page_response.url:
                parsed = urlparse(page_response.url)
                query_parsed = parse_qs(parsed.query)
                token_data['login_code'] = query_parsed['code']

    if not token_data['login_code']:
        error('Galaxy login failed, verify your username/password and try again.')
        return None
    return token_data['login_code']

def _save_login_token(loginSession, login_code):
    """Swaps the login code for a token and saves it. Returns True if the token was saved."""
    token_start = time.time()
    try:
        token_response = request(loginSession,GOG_TOKEN_URL,args={'client_id':GOG_CLIENT_ID ,'client_secret':GOG_SECRET, 'grant_type': 'authorization_code','code': login_code,'redirect_uri': GOG_GALAXY_REDIRECT_URL + '?origin=client'})
        token_json = token_response.json()
        token_json['expiry'] = token_start + token_json['expires_in']
    except (requests.RequestException, ValueError, KeyError, TypeError) as e:
        error('GOG did not give a token for this login (%s). A login code can only be used once and only for a short time, so please sign in again and paste the address right away.', e)
        return False
    save_token(token_json)
    return True

def cmd_login(user, passwd, browser=False):
    """Attempts to log into GOG Galaxy API and saves the resulting Token to disk.
    With browser=True the person signs in with a web browser instead of typing a password here.
    Returns True if a token was saved, False if not.
    """

    if browser:
        if user is not None or passwd is not None:
            warn("-browser: the username and password you gave are not used, you sign in on the GOG web page instead.")
        login_code = browser_login()
        if not login_code:
            return False
        return _save_login_token(makeGOGSession(True), login_code)

    login_data = {'user': user,
                  'passwd': passwd,
                  'auth_url': None,
                  'login_token': None,
                  'two_step_url': None,
                  'two_step_token': None,
                  'two_step_security_code': None,
                  'login_success': None
                  }


    # A password given on the command line is still honoured for existing
    # scripts, but it is exposed in shell history and process listings.
    if login_data['passwd'] is not None:
        warn("Passing the password on the command line is deprecated and insecure (it is visible in shell history and process lists). Omit it to be prompted without echo.")

    # prompt for login/password if needed
    if ( login_data['user'] is None ) or ( login_data['passwd'] ) is None:
        print("You must use a GOG or GOG Galaxy account, Google/Discord sign-ins are not currently supported.")
    if login_data['user'] is None:
        login_data['user'] = input("Username: ")
    if login_data['passwd'] is None:
        login_data['passwd'] = getpass.getpass("Password: ")

    token_data = {'user': login_data['user'],
                  'passwd': login_data['passwd'],
                  'auth_url': None,
                  'login_token': None,
                  'totp_url': None,
                  'totp_token': None,
                  'totp_security_code': None,
                  'two_step_url': None,
                  'two_step_token': None,
                  'two_step_security_code': None,
                  'login_code':None
                  }




    loginSession = makeGOGSession(True)

    login_code = _login_with_password(loginSession, token_data)
    if not login_code:
        return False
    return _save_login_token(loginSession, login_code)

def makeGitHubSession(authenticatedSession=False):
    gitSession = requests.Session()
    gitSession.headers={'User-Agent':USER_AGENT,'Accept':'application/vnd.github.v3+json'}
    return gitSession

def makeGOGSession(loginSession=False):
    gogSession = requests.Session()
    if not loginSession:
        gogSession.token = load_token()
        try:
            gogSession.headers={'User-Agent':USER_AGENT,'Authorization':'Bearer ' + gogSession.token['access_token']}
        except (KeyError, AttributeError):
            error('failed to find valid token (Please login and retry)')
            sys.exit(1)
    return gogSession

# Token storage defaults to password-protected AES-256-GCM. Set token_mode = plain in the config file (or the environment variable
# GOGREPO_TOKEN_MODE=plain, which wins) explicitly for unattended machines; this writes readable JSON and is not encrypted.
TOKEN_MODE_ENV = 'GOGREPO_TOKEN_MODE'
_TOKEN_PASSWORD = None
_TOKEN_ENVELOPE_FORMAT = 'gogrepo-token'
_TOKEN_ENVELOPE_VERSION = 1
_TOKEN_SCRYPT_N = 2 ** 14
_TOKEN_SCRYPT_R = 8
_TOKEN_SCRYPT_P = 1
# What a token file may ask for when it is read. The parameters sit in the file, so a damaged or edited file could ask for any amount of
# memory or time (or for a value that makes scrypt fail with an unreadable message). Memory is about 128 * N * r bytes.
_TOKEN_SCRYPT_MAX_MEMORY = 256 * 1024 * 1024
_TOKEN_SCRYPT_LIMITS = {'kdf_n': (2 ** 14, 2 ** 20), 'kdf_r': (8, 32), 'kdf_p': (1, 16)}     # smallest and largest value of each


def _token_mode():
    """'encrypted' or 'plain': the environment variable GOGREPO_TOKEN_MODE if it is set, else the token_mode setting of the config file
    (default encrypted; the file's value was checked when it was read)."""
    if TOKEN_MODE_ENV not in os.environ:
        return SETTING_VALUES['token_mode']
    mode = os.environ[TOKEN_MODE_ENV].strip().lower()
    if mode not in ('encrypted', 'plain'):
        raise ValueError('%s must be "encrypted" or "plain"' % TOKEN_MODE_ENV)
    return mode


class TokenFileError(ValueError):
    """The token file is damaged, not a token file of this program, or of a version this program does not know. A ValueError, as these
    errors always were; the class lets the top level print the message without a traceback."""


class TokenModuleMissing(RuntimeError):
    """The token file needs the 'cryptography' package and it is not installed. A RuntimeError, as it always was; the class lets the top
    level print the message without a traceback."""


def _token_crypto():
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError:
        raise TokenModuleMissing('Encrypted token storage requires the "cryptography" package. Install it with: python -m pip install cryptography')
    return AESGCM


_TOKEN_PLAIN_FALLBACK_WARNED = False


def _existing_token_state(filepath):
    """What is at filepath, judged without decrypting anything: 'none' (no file), 'plain', 'encrypted', or 'unreadable' (damaged, not
    JSON, or not a token file of this program and version)."""
    if not os.path.exists(filepath):
        return 'none'
    try:
        with open(filepath, mode='r', encoding='utf-8') as r:
            envelope = json.load(r)
    except (OSError, ValueError):
        return 'unreadable'
    if isinstance(envelope, dict) and envelope.get('format') == _TOKEN_ENVELOPE_FORMAT and envelope.get('version') == _TOKEN_ENVELOPE_VERSION:
        if envelope.get('encryption') == 'plain':
            return 'plain'
        if envelope.get('encryption') == 'encrypted':
            return 'encrypted'
    return 'unreadable'


def _token_mode_for_writing(filepath):
    """'plain' or 'encrypted': the mode to write the token file in. The default is encrypted. If the "cryptography" package is missing
    the token is written as plain text instead, with one warning per run, but ONLY when that cannot destroy anything and nobody asked
    for encryption: never over an existing encrypted token file (or one that cannot be read), and never when GOGREPO_TOKEN_MODE=encrypted
    was set on purpose; those stop with a message that says to install the package."""
    global _TOKEN_PLAIN_FALLBACK_WARNED
    mode = _token_mode()
    if mode == 'plain':
        return 'plain'
    try:
        _token_crypto()
        return 'encrypted'
    except TokenModuleMissing:
        pass
    install = 'python -m pip install cryptography'
    if os.environ.get(TOKEN_MODE_ENV) is not None:
        raise TokenModuleMissing('%s=encrypted asks for an encrypted token file, which needs the "cryptography" package. Install it with: %s '
                                 '(or set %s=plain, or token_mode = plain in the config file, for a readable plain-text token file)' % (TOKEN_MODE_ENV, install, TOKEN_MODE_ENV))
    state = _existing_token_state(filepath)
    if state == 'encrypted':
        raise TokenModuleMissing('The existing %s is encrypted and the "cryptography" package that writes it is not installed, so it is not '
                                 'replaced by a plain-text file. Install it with: %s' % (filepath, install))
    if state == 'unreadable':
        raise TokenModuleMissing('The existing %s cannot be read, so it is not replaced by a plain-text file. Install the "cryptography" package '
                                 '(%s), or delete %s and run the login command again' % (filepath, install, filepath))
    if not _TOKEN_PLAIN_FALLBACK_WARNED:
        _TOKEN_PLAIN_FALLBACK_WARNED = True
        warn('The "cryptography" package is not installed, so %s is saved as readable plain text and is NOT encrypted. Install it '
             '(%s) for a password-encrypted token file, or set token_mode = plain in the config file to stop this warning.' % (filepath, install))
    return 'plain'


TOKEN_PASSWORD_ATTEMPTS = 3        # how often a wrong password is asked for again when someone is there to type it


class TokenPasswordError(ValueError):
    """The token file could not be decrypted with the passwords that were typed (or it is damaged)."""


def _forget_token_password():
    global _TOKEN_PASSWORD
    _TOKEN_PASSWORD = None


def _can_prompt_again():
    """True when the program is run from a terminal, so that asking for the password again makes sense (not in a scheduled task or a pipe)."""
    try:
        return bool(sys.stdin and sys.stdin.isatty())
    except (AttributeError, ValueError):
        return False


def _token_password(create=False):
    """Ask once per process; never persist the password or accept it on the command line."""
    global _TOKEN_PASSWORD
    if _TOKEN_PASSWORD is None:
        if create:
            # A new password is typed twice. If the two do not match (or nothing was typed) it is asked for again, up to
            # TOKEN_PASSWORD_ATTEMPTS times, when someone is at a terminal to type it; otherwise one attempt and the error, as before.
            attempts = TOKEN_PASSWORD_ATTEMPTS if _can_prompt_again() else 1
            for attempt in range(1, attempts + 1):
                first = getpass.getpass('Create password for gog-token.json: ')
                second = getpass.getpass('Confirm token password: ')
                if not first:
                    problem, failure = 'The password must not be empty.', 'Token password must not be empty'
                elif first != second:
                    problem, failure = 'The two passwords do not match.', 'Token passwords do not match'
                else:
                    break
                if attempt == attempts:
                    raise ValueError(failure)
                error('%s Please try again (%d of %d).' % (problem, attempt, attempts))
            _TOKEN_PASSWORD = first
        else:
            typed = getpass.getpass('Password for gog-token.json: ')
            if not typed:                   # Refactoring: the empty answer used to stay in _TOKEN_PASSWORD, so a second call did not ask again
                raise ValueError('Token password must not be empty')
            _TOKEN_PASSWORD = typed
    return _TOKEN_PASSWORD


def _token_key(password, salt, n=None, r=None, p=None):
    n, r, p = n or _TOKEN_SCRYPT_N, r or _TOKEN_SCRYPT_R, p or _TOKEN_SCRYPT_P      # looked up now, not when the function was defined
    # maxmem is passed on purpose: the default of Python (32 MiB) refuses N = 2**15 with r = 8, so a stronger setting would fail to save
    return hashlib.scrypt(password.encode('utf-8'), salt=salt, n=n, r=r, p=p, dklen=32, maxmem=_TOKEN_SCRYPT_MAX_MEMORY + 1024 * 1024)


def _token_kdf_parameters(envelope, filepath):
    """(n, r, p) from a token file, or a TokenFileError if a value is missing, not a whole number, or outside what this program accepts."""
    values = []
    for key in ('kdf_n', 'kdf_r', 'kdf_p'):
        value = envelope.get(key)
        low, high = _TOKEN_SCRYPT_LIMITS[key]
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise TokenFileError('%s is not usable: %s must be a whole number from %d to %d (it is %r)' % (filepath, key, low, high, value))
        values.append(value)
    n, r, p = values
    if n & (n - 1):
        raise TokenFileError('%s is not usable: kdf_n must be a power of two (it is %d)' % (filepath, n))
    if 128 * n * r > _TOKEN_SCRYPT_MAX_MEMORY:
        raise TokenFileError('%s is not usable: its key derivation would need more than %d MiB of memory' % (filepath, _TOKEN_SCRYPT_MAX_MEMORY // 2 ** 20))
    return n, r, p


def _token_field(envelope, key, size, filepath):
    """The base64 field `key` of a token file as bytes (of exactly `size` bytes if given), or a TokenFileError."""
    try:
        value = base64.b64decode(envelope[key], validate=True)
    except (KeyError, TypeError, ValueError):       # missing, not text, or not base64 (binascii.Error is a ValueError)
        raise TokenFileError('%s is not usable: %s is missing or damaged' % (filepath, key))
    if (size is not None and len(value) != size) or not value:
        raise TokenFileError('%s is not usable: %s has the wrong length' % (filepath, key))
    return value


def _write_token_json(token, filepath):
    mode = _token_mode_for_writing(filepath)
    state = _existing_token_state(filepath)
    envelope = {
        'format': _TOKEN_ENVELOPE_FORMAT,
        'version': _TOKEN_ENVELOPE_VERSION,
        'encryption': mode,
    }
    if mode == 'plain':
        if state == 'encrypted':
            warn('%s was encrypted and is now saved as readable plain text, because the token mode is plain (token_mode in the config file or '
                 '%s). Set it to encrypted and log in again to get an encrypted file again.' % (filepath, TOKEN_MODE_ENV))
        envelope['token'] = token
    else:
        AESGCM = _token_crypto()
        salt = os.urandom(16)
        nonce = os.urandom(12)
        # A password that was not typed earlier in this run (nothing was read: a login) is a NEW password and is asked for twice, also over an
        # existing encrypted file: that file is replaced, not opened, so a single typo could set a password that nobody knows. After a
        # read (an update, a refresh) the password is already known and nothing is asked.
        password = _token_password(create=True)
        n, r, p = _TOKEN_SCRYPT_N, _TOKEN_SCRYPT_R, _TOKEN_SCRYPT_P         # the values that make the key are the ones written to the file
        key = _token_key(password, salt, n, r, p)
        ciphertext = AESGCM(key).encrypt(nonce, json.dumps(token, separators=(',', ':')).encode('utf-8'),
                                         _TOKEN_ENVELOPE_FORMAT.encode('ascii'))
        envelope.update({
            'kdf': 'scrypt',
            'kdf_n': n,
            'kdf_r': r,
            'kdf_p': p,
            'salt': base64.b64encode(salt).decode('ascii'),
            'nonce': base64.b64encode(nonce).decode('ascii'),
            'ciphertext': base64.b64encode(ciphertext).decode('ascii'),
        })
    atomic_write_text(filepath, lambda w: json.dump(envelope, w, indent=2, sort_keys=True), mode=0o600)


def _read_token_json(filepath):
    try:
        with open(filepath, mode='r', encoding='utf-8') as r:
            envelope = json.load(r)
    except ValueError:                                  # not JSON (and not valid UTF-8: UnicodeDecodeError is a ValueError)
        raise TokenFileError('%s is damaged: it is not a token file' % filepath)
    if not isinstance(envelope, dict) or envelope.get('format') != _TOKEN_ENVELOPE_FORMAT:
        raise TokenFileError('unrecognised token file format in %s' % filepath)
    if envelope.get('version') != _TOKEN_ENVELOPE_VERSION:
        raise TokenFileError('unsupported token file version in %s' % filepath)
    encryption = envelope.get('encryption')
    if encryption == 'plain':
        token = envelope.get('token')
    elif encryption == 'encrypted':
        if envelope.get('kdf') != 'scrypt':
            raise TokenFileError('%s is not usable: unsupported key derivation function' % filepath)
        try:
            AESGCM = _token_crypto()
        except TokenModuleMissing:
            raise TokenModuleMissing('%s is encrypted, but the "cryptography" package that opens it is not installed. Install it with: '
                                     'python -m pip install cryptography' % filepath)
        salt = _token_field(envelope, 'salt', 16, filepath)
        nonce = _token_field(envelope, 'nonce', 12, filepath)
        ciphertext = _token_field(envelope, 'ciphertext', None, filepath)
        n, r, p = _token_kdf_parameters(envelope, filepath)     # checked before any password is asked for
        # A wrong (or empty) password is asked for again, up to TOKEN_PASSWORD_ATTEMPTS times, if there is a terminal; otherwise one attempt.
        attempts = TOKEN_PASSWORD_ATTEMPTS if _can_prompt_again() else 1
        for attempt in range(1, attempts + 1):
            try:
                password = _token_password()
            except ValueError:                                  # nothing was typed
                if attempt == attempts:
                    raise
                error('The password must not be empty. Please try again (%d of %d).' % (attempt, attempts))
                continue
            key = _token_key(password, salt, n, r, p)
            try:
                plaintext = AESGCM(key).decrypt(nonce, ciphertext, _TOKEN_ENVELOPE_FORMAT.encode('ascii'))
                break
            except Exception:
                _forget_token_password()                        # the wrong one must not be kept and used again
                if attempt == attempts:
                    # Do not fall back to the legacy token file on a bad password or damaged ciphertext.
                    raise TokenPasswordError('could not decrypt token file (wrong password or damaged file)')
                error('Wrong password. Please try again (%d of %d).' % (attempt, attempts))
        try:
            token = json.loads(plaintext.decode('utf-8'))
        except ValueError:
            raise TokenFileError('%s is damaged: what it holds is not a token' % filepath)
    else:
        raise TokenFileError('%s is not usable: unsupported token encryption mode %r' % (filepath, encryption))
    if not isinstance(token, dict):
        raise TokenFileError('%s is not usable: it does not contain a token' % filepath)
    return token


def save_token(token):
    info('saving token...')
    filepath = TOKEN_FILENAME
    try:
        _write_token_json(token, filepath)
        info('saved token')
    except KeyboardInterrupt:
        _write_token_json(token, filepath)
        info('saved token')
        raise


def load_token(filepath=None):
    """Read the new JSON token first; read the legacy .dat file only when JSON is absent."""
    info('loading token...')
    if filepath is not None:
        # Explicit paths are useful to callers/tests and refer to the new JSON format.
        try:
            return _read_token_json(filepath)
        except FileNotFoundError:
            return {}
    if os.path.exists(TOKEN_FILENAME):
        # A corrupt or undecryptable JSON file is an error, never a reason to use stale legacy data.
        return _read_token_json(TOKEN_FILENAME)
    if os.path.exists(LEGACY_TOKEN_FILENAME):
        with open(LEGACY_TOKEN_FILENAME, mode='r', encoding='utf-8') as r:
            legacy = _load_legacy_literal(r.read())
        if not isinstance(legacy, dict):
            raise ValueError('legacy token file does not contain a dictionary')
        # Migration writes only the new file; the legacy file is left untouched.
        save_token(legacy)
        return legacy
    return {}



class UpdateNarrowing(object):
    """What an update with these operating-system and language lists would take out of the manifest (see update_narrowing)."""
    def __init__(self):
        self.files = 0             # installer entries that no longer fit
        self.games = 0             # in this many games
        self.os_types = set()      # entries dropped because of their operating system
        self.languages = set()     # entries dropped because of their language


def update_narrowing(gamesdb, os_list, lang_list, lang_fallback, ids, skipids):
    """The installer entries in the manifest that an update with these lists would drop, for the games it could fetch (all of them, or the
    ones named by ids, without skipids). An update replaces the installers of every game it fetches by the ones for the chosen operating
    systems and languages, with the same filter that it uses (filter_languages, with the English fallback of the default language);
    extras are not filtered by an update, so they do not count."""
    result = UpdateNarrowing()
    if not gamesdb or not os_list or not lang_list:
        return result
    valid_langs = [LANG_TABLE[lang] for lang in lang_list]
    fallback_name = LANG_TABLE[lang_fallback] if lang_fallback else None
    games = [game for game in gamesdb if media_of(game) != GOG_MEDIA_TYPE_MOVIE]      # movies are not chosen by -os or -lang
    if ids:
        selected = resolve_game_ids(gamesdb, ids).selected
        games = [game for game in games if game.id in selected]
    if skipids:
        skipped = resolve_game_ids(gamesdb, skipids).selected
        games = [game for game in games if game.id not in skipped]
    for game in games:
        dropped = []
        for kind in ('downloads', 'galaxyDownloads', 'sharedDownloads'):
            entries = getattr(game, kind, [])
            kept = set(id(entry) for entry in filter_languages([e for e in entries if e.os_type in os_list], valid_langs, fallback_name))
            dropped += [entry for entry in entries if id(entry) not in kept]
        if dropped:
            result.games += 1
            result.files += len(dropped)
            for entry in dropped:
                if entry.os_type not in os_list:
                    result.os_types.add(entry.os_type)
                else:
                    result.languages.add(entry.lang)
    return result


def warn_if_update_narrows_manifest(gamesdb, os_list, lang_list, lang_fallback, ids, skipids, partial):
    """Warns (only warns) when the update that is about to start would remove installer entries for other operating systems or
    languages from the manifest. The files stay on disk, but 'clean' would take them for orphans, and a later update that includes
    them adds the entries back as new ones, which download then has to check again (it does not download them again if they are right)."""
    found = update_narrowing(gamesdb, os_list, lang_list, lang_fallback, ids, skipids)
    if not found.files:
        return
    reasons = ' and '.join(part for part in (
        'operating system(s) %s' % ', '.join(sorted(found.os_types)) if found.os_types else '',
        'language(s) %s' % ', '.join(sorted(found.languages)) if found.languages else '') if part)
    warn('This update is limited to operating system(s) %s and language(s) %s, but the manifest also holds %s%d installer file(s) of %d game(s) '
         'for %s.' % (', '.join(os_list), ', '.join(lang_list), 'up to ' if partial else '', found.files, found.games, reasons))
    warn('For %s these entries are removed from the manifest. The files stay on disk, but \'clean\' would move them to %s, and a later update that '
         'includes them again has them added back as new entries (download then checks them, and fetches only what is not right).'
         % ('the games that this update fetches (the new and updated ones, or the ones named with -ids)' if partial
            else 'every game that this update fetches (all games, or the ones named with -ids)', ORPHAN_DIR_NAME))
    warn('If that is not what you want, stop now (Ctrl-C) and run update again with all the operating systems and languages that you use '
         '(-os, -lang), or put them into the config file.')


def cmd_update(os_list, lang_list, skipknown, updateonly, partial, ids, skipids,skipHidden,installers,resumemode,strict,strictDupe,strictDownloadsUpdate,strictExtrasUpdate,md5xmls,noChangeLogs,diagnostic,lang_fallback=None,tags=None,skiptags=None,movies=False,moviequality='best',notags=False):
    media_type = GOG_MEDIA_TYPE_GAME
    quality_tokens = parse_movie_quality(moviequality)
    tags, skiptags = list(tags or []), list(skiptags or [])    # entry 39: -tags / -skiptags (names of the tags of your GOG library)
    tag_wanted, tag_unwanted = tag_keys(tags), tag_keys(skiptags)
    tag_filter = bool(tags or skiptags or notags)
    known_tag_keys, tags_refreshed, pages_complete, tag_skipped_count = set(), 0, False, 0
    items = []
    known_ids = []
    known_titles = []
    i = 0

    api_url  = GOG_ACCOUNT_URL
    api_url += "/getFilteredProducts"


    gamesdb = load_manifest()
    migrated_names = migrate_unsafe_file_names(gamesdb)
    if migrated_names:
        info('%d file name(s) in the manifest were not portable and got a portable name; the files are renamed by the next download, verify or clean' % migrated_names)
        run_report.count('file names made portable', migrated_names)
        save_manifest(gamesdb)
    save_partial = partial
    save_skipknown = skipknown
    save_updateonly = updateonly

    if not gamesdb and not skipknown and not updateonly:
        partial = False;

    if partial:
        skipknown = True;
        updateonly = True;

    updateSession = makeGOGSession()

    failure_counts = {}     # game id (as text: the manifest is JSON) -> how many times in a row its details could not be fetched; kept in the resume
                            # manifest, also when it is complete
    resumedb = load_resume_manifest()           # [] if there is no resume file; a file that cannot be used stops the run (with a message)
    if not resumedb:
        resumedb = None
        needresume = False
    else:
        resumeprops = check_resume_manifest(resumedb)
        resumedb.pop()                          # the properties record
        failure_counts = dict(resumeprops.get('failure_counts') or {})
        needresume = resumemode != "noresume" and not resumeprops.get('complete', False)       # (checked above: a file of this version has 'complete')
        resume_manifest_syntax_version = resumeprops.get('resume_manifest_syntax_version', -1)
        if resume_manifest_syntax_version != RESUME_MANIFEST_SYNTAX_VERSION:
            warn('Incompatible Resume Manifest Version Detected.')
            if resumeprops.get('complete', False):
                warn('Incompatible Resume Manifest Has Already Been Completed And Will Be Automatically Discarded')
                resumedb = None
                needresume = False
            else:
                inp = None

                while (inp not in ["D","d","A","a"]):
                    try:
                        inp = input("(D)iscard incompatible manifest or (A)bort? (D/d/A/a): ")
                    except EOFError:            # nobody can answer (a scheduled task): do not guess
                        error("The resume file '%s' is of an incompatible version and cannot be asked about here (no terminal). Nothing was changed. "
                              "Run 'update' in a terminal to discard or keep it, or delete the file to start without it." % RESUME_MANIFEST_FILENAME)
                        raise SystemExit(1)

                    if (inp in ["D","d"]):
                        warn("Discarding")
                        resumedb = None
                        needresume = False
                    elif (inp in ["A","a"]):
                        warn("Aborting")
                        sys.exit()

    if (needresume):
        info('incomplete update detected, resuming...')
        save_os_list = os_list
        os_list = resumeprops['os_list']
        save_lang_list = lang_list
        lang_list = resumeprops['lang_list']
        save_lang_fallback = lang_fallback
        lang_fallback = resumeprops.get('lang_fallback')   # old resume files have none: strict, as before
        save_installers = installers
        installers = resumeprops['installers']
        save_strict = strict
        strict = resumeprops['strict']
        save_strictDupe = strictDupe
        save_strictDownloadsUpdate = strictDownloadsUpdate
        save_strictExtrasUpdate = strictExtrasUpdate
        save_md5xmls = md5xmls
        save_noChangeLogs = noChangeLogs
        save_diagnostic = diagnostic
        save_movies = movies                    # the request of this run; the resume pass below uses what the interrupted run saved
        save_moviequality = moviequality
        try:
            partial = resumeprops['partial']
        except KeyError:
            pass
        try:
            skipknown = resumeprops['skipknown']
        except KeyError:
            pass
        try:
            updateonly = resumeprops['updateonly']
        except KeyError:
            pass
        try:
            strictDupe = resumeprops['strictDupe']
        except KeyError:
            strictDupe = True
        try:
           strictDownloadsUpdate = resumeprops['strictDownloadsUpdate']
        except KeyError:
            strictDownloadsUpdate = True
        try:
            strictExtrasUpdate = resumeprops['strictExtrasUpdate']
        except KeyError:
            strictExtrasUpdate = False
        try:
           md5xmls = resumeprops['md5xmls']
        except KeyError:
            md5xmls = True
        movies = resumeprops.get('movies', False)                     # old resume files: no movies
        moviequality = resumeprops.get('moviequality', 'best')
        quality_tokens = parse_movie_quality(moviequality)
        try:
            noChangeLogs = resumeprops['noChangeLogs']
        except KeyError:
            noChangeLogs = False
        try:
            diagnostic = resumeprops['diagnostic']
        except KeyError:
            diagnostic = False

        items = resumedb
        items_count = len(items)
        print_padding = len(str(items_count))

    else:
        # Make convenient list of known ids11
        for item in gamesdb:
            known_ids.append(item.id)

        idsOriginal = ids[:]

        for item in gamesdb:
            known_titles.append(item.title)

        narrow_ids, narrow_skipids = ids, skipids
        if tag_filter:      # the manifest's own tag data tells which games this update is likely to fetch
            guess = select_games_by_tags(gamesdb, tags, skiptags, notags)
            if not guess.fatal:
                if guess.selected is not None and not ids:
                    narrow_ids = [str(game_id) for game_id in guess.selected] or ids
                narrow_skipids = list(skipids) + [str(game_id) for game_id in guess.skipped]
        warn_if_update_narrows_manifest(gamesdb, os_list, lang_list, lang_fallback, narrow_ids, narrow_skipids, partial)
        known_by_id = dict((game.id, game) for game in gamesdb)

        # Fetch shelf data: the games, and with -movies the movies after them
        media_types = [GOG_MEDIA_TYPE_GAME] + ([GOG_MEDIA_TYPE_MOVIE] if movies else [])
        all_pages_complete = True
        for media_type in media_types:
            if media_type == GOG_MEDIA_TYPE_MOVIE and idsOriginal and not ids:
                break                           # every game that was asked for with -ids has been found: no movie is wanted
            what = 'movie' if media_type == GOG_MEDIA_TYPE_MOVIE else 'game'
            i, done, pages_complete = 0, False, False
            while not done:
                i += 1  # starts at page 1
                if i == 1:
                    info('fetching %s product data (page %d)...' % (what, i))
                else:
                    info('fetching %s product data (page %d / %d)...' % (what, i, json_data['totalPages']))
                data_response = request(updateSession,api_url,args={'mediaType': media_type,'sortBy': 'title','page': str(i)})
    #            with open("text.html","w+",encoding='utf-8') as f:
    #                f.write(data_response.text)
                try:
                    json_data = data_response.json()
                except ValueError:
                    error('failed to load product data (are you still logged in?)')
                    raise SystemExit(1)

                tag_map = tag_map_of(json_data)
                known_tag_keys.update(tag_key(name) for name in tag_map.values())
                # Parse out the interesting fields and add to items dict
                for item_json_data in json_data['products']:
                    # skip games marked as hidden
                    if skipHidden and (item_json_data.get('isHidden', False) is True):
                        continue

                    item = AttrDict()
                    item.id = item_json_data['id']
                    item.title = item_json_data['slug']
                    item.folder_name = _game_folder_name(item_json_data['slug'], MOVIE_FOLDER_SUFFIX if media_type == GOG_MEDIA_TYPE_MOVIE else '')
                    item.long_title = item_json_data['title']

                    item.genre = item_json_data['category']
                    item.image_url = item_json_data['image']
                    #item.image_urls[item.long_title] = item_json_data['image']
                    item.store_url = item_json_data['url']
                    item.media_type = media_type
                    item.rating = item_json_data['rating']
                    item.has_updates = bool(item_json_data['updates'])
                    item.old_title = None
                    #mirror these so they appear at the top of the json entry
                    item._title_mirror =  item.title
                    item._long_title_mirror = item.long_title
                    item._id_mirror =  item.id


                    # entry 39: the tag names of this game; the manifest entry of a game that is not fetched again gets them too
                    item.tag_names = product_tag_names(item_json_data, tag_map)
                    known_game = known_by_id.get(item.id)
                    if known_game is not None and getattr(known_game, 'tag_names', None) != item.tag_names:
                        known_game.tag_names = list(item.tag_names)
                        tags_refreshed += 1

                    item.gog_data = AttrDict()
                    for key in item_json_data:
                        try:
                            tmp_contents = item[key]
                            if tmp_contents != item_json_data[key]:
                                debug("GOG Data Key, %s , for item clashes with Item Data Key storing detailed info in secondary dict" % key)
                                item.gog_data[key] = item_json_data[key]
                        except Exception:
                            item[key] = item_json_data[key]


                    if not done:
                        if item.title not in skipids and str(item.id) not in skipids:
                            if ids:
                                if (item.title  in ids or str(item.id) in ids):  # support by game title or gog id
                                    info('scanning found "{}" in product data!'.format(item.title))
                                    try:
                                        ids.remove(item.title)
                                    except ValueError:
                                        try:
                                            ids.remove(str(item.id))
                                        except ValueError:
                                            warn("Somehow we have matched an unspecified ID. Huh ?")
                                    if not ids:
                                        done = True
                                else:
                                    continue


                            if tag_wanted and not game_has_any_tag(item, tag_wanted):
                                continue                # not one of the tagged games
                            if notags and game_tag_names(item):
                                continue                # -notags: this game has a tag (item.tag_names is what GOG sent just now)
                            if tag_unwanted and game_has_any_tag(item, tag_unwanted):
                                info('skipping "{}" (has a tag from -skiptags)'.format(item.title))
                                tag_skipped_count += 1
                                continue
                            if (not partial) or (updateonly and item.has_updates) or (skipknown and item.id not in known_ids):
                                 items.append(item)
                        else:
                            info('skipping "{}" found in product data!'.format(item.title))


                if i >= json_data['totalPages']:
                    done = True
                    pages_complete = True
            all_pages_complete = all_pages_complete and pages_complete
        pages_complete = all_pages_complete

        if tags_refreshed:
            info('the tags of %d game(s) in the manifest were refreshed' % tags_refreshed)
            save_manifest(gamesdb)
        if pages_complete:
            for option, wanted in (('-tags', tags), ('-skiptags', skiptags)):
                for tag in wanted:
                    if tag_key(tag) and tag_key(tag) not in known_tag_keys:
                        error("%s '%s' is not a tag of your GOG library." % (option, tag))
                        run_report.fail('%s %s' % (option, tag), 'no such tag')

        if not idsOriginal and not tag_filter and not updateonly and not skipknown:     # a run limited by -ids or tags never removes games
            validIDs = [item.id for item in items]
            left_alone = [] if movies else [game.id for game in gamesdb if media_of(game) == GOG_MEDIA_TYPE_MOVIE]     # not looked at, so not removed
            if left_alone:
                info('%d movie(s) in the manifest are left as they are: this update is without -movies' % len(left_alone))
            invalidItems = [itemID for itemID in known_ids if itemID not in validIDs and str(itemID) not in skipids and itemID not in left_alone]
            if len(invalidItems) != 0:
                warn('old games in manifest. Removing ...')
                for item in invalidItems:
                    warn('Removing id "{}" from manifest'.format(item))
                    item_idx = item_checkdb(item, gamesdb)
                    if item_idx is not None:
                        del gamesdb[item_idx]

        if ids and not updateonly and not skipknown:
            invalidTitles = [id for id in ids if id in known_titles]
            invalidIDs = [int(id) for id in ids if is_numeric_id(id) and int(id) in known_ids]
            invalids = invalidIDs + invalidTitles
            if invalids:
                formattedInvalids =  ', '.join(map(str, invalids))
                warn(' id(s) from {%s} were in your manifest but not in your product data ' % formattedInvalids)
                titlesToIDs = [(game.id,game.title) for game in gamesdb if game.title in invalidTitles]
                for invalidID in invalidIDs:
                    warn('Removing id "{}" from manifest'.format(invalidID))
                    item_idx = item_checkdb(invalidID, gamesdb)
                    if item_idx is not None:
                        del gamesdb[item_idx]
                for invalidID,invalidTitle in titlesToIDs:
                    warn('Removing id "{}" from manifest'.format(invalidTitle))
                    item_idx = item_checkdb(invalidID, gamesdb)
                    if item_idx is not None:
                        del gamesdb[item_idx]
                save_manifest(gamesdb)


        # bail if there's nothing to do
        if len(items) == 0:
            if partial:
                warn('no new game or updates found.')
            elif updateonly:
                warn('no new game updates found.')
            elif skipknown:
                warn('no new games found.')
            else:
                warn('nothing to do')
            if idsOriginal:
                formattedIds =  ', '.join(map(str, idsOriginal))
                warn('with id(s) from {%s}' % formattedIds)
            return


        items_count = len(items)
        print_padding = len(str(items_count))
        if tag_filter:
            info('limited by tags: %d game(s) selected%s' % (items_count, ', %d skipped by -skiptags' % tag_skipped_count if skiptags else ''))
        if not idsOriginal and not tag_filter and not updateonly and not skipknown:
            info('found %d games !!%s' % (items_count, '!'*int(items_count/100)))  # teehee
            if skipids:
                formattedSkipIds =  ', '.join(map(str, skipids))
                info('not including id(s) from {%s}' % formattedSkipIds)


    # fetch item details
    i = 0
    resumedb = sorted(items, key=lambda item: item.title)
    resumeprop = {'resume_manifest_syntax_version':RESUME_MANIFEST_SYNTAX_VERSION,'os_list':os_list,'lang_list':lang_list,'lang_fallback':lang_fallback,'installers':installers,'strict':strict,'complete':False,'skipknown':skipknown,'partial':partial,'updateonly':updateonly,'strictDupe':strictDupe,'strictDownloadsUpdate':strictDownloadsUpdate,'strictExtrasUpdate':strictExtrasUpdate,'md5xmls':md5xmls,'movies':movies,'moviequality':moviequality,'noChangeLogs':noChangeLogs,'diagnostic':diagnostic}
    resumeprop['failure_counts'] = failure_counts
    resumedb.append(resumeprop)
    save_resume_manifest(resumedb)

    resumedbInitLength = len(resumedb)
    try:
        for item in sorted(items, key=lambda item: item.title):
            api_url  = GOG_ACCOUNT_URL
            api_url += ("/movieDetails/{}.json" if media_of(item) == GOG_MEDIA_TYPE_MOVIE else "/gameDetails/{}.json").format(item.id)



            i += 1
            info("(%*d / %d) fetching game details for %s..." % (print_padding, i, items_count, item.title))

            processed_successfully = False
            try:
                response = request(updateSession,api_url)

                item_json_data = response.json()
                is_movie = media_of(item) == GOG_MEDIA_TYPE_MOVIE
                if is_movie:        # a movie's downloads are a flat list: make them look like a game's, with the wanted language and qualities only
                    item_json_data['downloads'], movie_lang_list = prepare_movie_downloads(item_json_data.get('downloads'), lang_list, quality_tokens, item.long_title)
                dl_langs, dl_os, dl_fallback = (movie_lang_list, [MOVIE_OS_TYPE], None) if is_movie else (lang_list, os_list, lang_fallback)

                item.bg_url = item_json_data['backgroundImage']
                item.bg_urls = AttrDict()
                item.bg_urls_complete = True
                if urlparse(item.bg_url).path != "":
                    item.bg_urls[item.long_title] = item.bg_url
                item.serial = item_json_data['cdKey']
                if (not(item.serial.isprintable())): #Probably encoded in UTF-16
                    pserial = item.serial
                    if (len(pserial) % 2): #0dd
                        pserial=pserial+"\x00"
                    pserial = bytes(pserial,"UTF-8")
                    pserial = pserial.decode("UTF-16")
                    if pserial.isprintable():
                        item.serial = pserial
                    else:
                        warn('Game serial code is unprintable, storing raw')
                item.serials = AttrDict()
                if item.serial != '':
                    item.serials[item.long_title] = item.serial
                item.used_titles = [item.long_title]
                item.forum_url = item_json_data['forumLink']
                if (noChangeLogs):
                    item_json_data['changelog'] = '' #Doing it this way prevents it getting stored as Detailed GOG Data later (which causes problems because it then lacks the changelog_end demarcation and becomes almost impossible to parse)
                item.changelog = item_json_data['changelog']
                item.changelog_end = None
                item.release_timestamp = item_json_data['releaseTimestamp']
                item.gog_messages = item_json_data['messages']
                item.downloads = []
                item.galaxyDownloads = []
                item.sharedDownloads = []
                item.extras = []
                item.detailed_gog_data = AttrDict()
                for key in item_json_data:
                    if key not in ["downloads","extras","galaxyDownloads","dlcs"]: #DLCS lose some info in processing, need to fix that when extending.  #This data is going to be stored after filtering (#Consider storing languages / OSes in case new ones are added)
                        try:
                            tmp_contents = item[key]
                            if tmp_contents != item_json_data[key]:
                                debug("Detailed GOG Data Key, %s , for item clashes with Item Data Key attempting to store detailed info in secondary dict" % key)
                                try:
                                    tmp_contents = item.gog_data[key]
                                    if tmp_contents != item_json_data[key]:
                                        debug("GOG Data Key, %s  ,for item clashes with Item Secondary Data Key storing detailed info in tertiary dict" % key)
                                        item.detailed_gog_data[key] = item_json_data[key]
                                except Exception:
                                    item.gog_data[key] = item_json_data[key]
                        except Exception:
                            item[key] = item_json_data[key]
                # parse json data for downloads/extras/dlcs
                product_api_context = AttrDict(product_id=item.id, download_links=None)
                downloads_dict = dict(item_json_data['downloads'])
                available_langs = list(downloads_dict.keys())
                available_os_types = dict()
                for available_lang in available_langs:
                        available_os_types[available_lang] =  list(downloads_dict[available_lang].keys())
                item.available_langs = AttrDict()
                item.available_langs[item.long_title] = available_langs
                item.available_os_types = AttrDict()
                item.available_os_types[item.long_title] = available_os_types
                filter_downloads(item.downloads, item_json_data['downloads'], dl_langs, dl_os,md5xmls,updateSession,product_api_context,diagnostic,dl_fallback)
                filter_downloads(item.galaxyDownloads, item_json_data['galaxyDownloads'], dl_langs, dl_os,md5xmls,updateSession,product_api_context,diagnostic,dl_fallback)
                filter_extras(item.extras, item_json_data['extras'],md5xmls,updateSession,product_api_context,diagnostic)
                filter_dlcs(item, item_json_data['dlcs'], dl_langs, dl_os,md5xmls,updateSession,product_api_context,diagnostic,dl_fallback)


                #Indepent Deduplication to make sure there are no doubles within galaxyDownloads or downloads to avoid weird stuff with the comprehention.
                item.downloads = deDuplicateList(merge_language_duplicates(item.downloads,strictDupe),{},strictDupe)
                item.galaxyDownloads = deDuplicateList(merge_language_duplicates(item.galaxyDownloads,strictDupe),{},strictDupe)

                item.sharedDownloads = share_equal_entries(item.downloads, item.galaxyDownloads)
                if (installers=='galaxy' and not is_movie):
                    item.downloads = []
                else:
                    item.downloads = [x for x in item.downloads if not any(same_file_entry(x, shared) for shared in item.sharedDownloads)]
                if (installers=='standalone'):
                    item.galaxyDownloads = []
                else:
                    item.galaxyDownloads = [x for x in item.galaxyDownloads if not any(same_file_entry(x, shared) for shared in item.sharedDownloads)]

                existingItems = {}
                item.downloads = deDuplicateList(item.downloads,existingItems,strictDupe)
                item.galaxyDownloads = deDuplicateList(item.galaxyDownloads,existingItems,strictDupe)
                item.sharedDownloads = deDuplicateList(item.sharedDownloads,existingItems,strictDupe)
                item.extras = deDuplicateList(item.extras,existingItems,strictDupe)

                # update gamesdb with new item
                item_idx = item_checkdb(item.id, gamesdb)
                if item_idx is not None:
                    handle_game_updates(gamesdb[item_idx], item,strict, strictDownloadsUpdate, strictExtrasUpdate)
                    gamesdb[item_idx] = item
                    run_report.count('known games re-checked')
                else:
                    gamesdb.append(item)
                    run_report.count('new games added')
                processed_successfully = True
                failure_counts.pop(str(item.id), None)  # it works now: the count of failures in a row starts again
            except Exception as e:
                warn("The handled exception was:")
                log_exception('error')
                warn("End exception report.")
                run_report.fail(str(getattr(item, 'title', item)), "could not be fetched or processed: %s: %s" % (type(e).__name__, e))
                failure_counts[str(item.id)] = failure_counts.get(str(item.id), 0) + 1
            # Keep failed games in the resume manifest. They can then be retried
            # on the next invocation instead of silently being marked complete.
            # Not for ever: after RESUME_RETRY_COUNT retries a game is given up. Otherwise a game whose details can never be fetched would
            # stay in the resume manifest for ever, and every update would only resume it and never get to the update that was asked for.
            if not processed_successfully and failure_counts[str(item.id)] > RESUME_RETRY_COUNT:
                warn("giving up on '%s' (id %s) for now: its details could not be fetched %d time%s in a row. It is no longer kept in the resume "
                     "manifest, so it does not hold back the next update; every update that includes it still tries it once and reports the "
                     "failure again, until it works." % (getattr(item, 'title', item), item.id, failure_counts[str(item.id)],
                                                         '' if failure_counts[str(item.id)] == 1 else 's'))
                processed_successfully = True           # not a success: it only leaves the list of pending games (run_report.fail has been called)
            if processed_successfully:
                resumedb.remove(item)
            # Refactoring: this used to save after EVERY game in the default (-standard/-updateonly/-skipknown)
            # modes. Every save re-formats the whole manifest, which takes seconds on a large library and is far
            # more than fetching one game's details, so all modes now save every RESUME_SAVE_THRESHOLD games.
            # Manifest and resume manifest are always saved together, so an interrupted run resumes cleanly.
            if (resumedbInitLength - len(resumedb)) % RESUME_SAVE_THRESHOLD == 0:
                save_manifest(gamesdb)
                save_resume_manifest(resumedb)
    except KeyboardInterrupt:
        # Refactoring: with batched saves, Ctrl-C would lose the games fetched since the last save.
        # Save them now (the atomic save leaves the old files intact if this is interrupted again).
        warn('interrupted - saving the games fetched so far (press Ctrl-C again to skip)')
        save_manifest(gamesdb)
        save_resume_manifest(resumedb)
        raise

    global_dupes = []
    sorted_gamesdb =  sorted(gamesdb, key = lambda game : game.title)
    for game in sorted_gamesdb:
        if game not in global_dupes:
            index = sorted_gamesdb.index(game)
            dupes = [game]
            while (len(sorted_gamesdb)-1 >= index+1 and sorted_gamesdb[index+1].title == game.title):
                dupes.append(sorted_gamesdb[index+1])
                index = index + 1
            if len(dupes) > 1:
                global_dupes.extend(dupes)

    for dupe in global_dupes:
        dupe.folder_name = _game_folder_name(dupe.title, "_" + str(dupe.id))
    #Store stuff in the DB in alphabetical order
    sorted_gamesdb =  sorted(gamesdb, key = lambda game : game.title)
    # save the manifest to disk
    save_manifest(sorted_gamesdb,update_md5_xml=md5xmls,delete_md5_xml=md5xmls)
    # The resume manifest is complete only when its only remaining entry is
    # the properties record. Failed game entries intentionally remain pending.
    resumeprop['complete'] = len(resumedb) == 1
    save_resume_manifest(resumedb)
    note_unknown_languages(sorted_gamesdb)          # what the whole manifest holds, also for the games this run did not fetch again
    flush_summarised()
    if not resumeprop['complete']:
        pending_count = len(resumedb) - 1
        warn('%d game(s) could not be processed and remain in the resume manifest; run update again to retry them (a game is given up after %d '
             'retr%s).' % (pending_count, RESUME_RETRY_COUNT, 'y' if RESUME_RETRY_COUNT == 1 else 'ies'))
    elif needresume:
        info('resume completed')
        if (resumemode != 'onlyresume'):
            info('returning to specified download request...')
            cmd_update(save_os_list, save_lang_list, save_skipknown, save_updateonly, save_partial, ids, skipids,skipHidden,save_installers,resumemode,save_strict,save_strictDupe,save_strictDownloadsUpdate,save_strictExtrasUpdate,save_md5xmls,save_noChangeLogs,save_diagnostic,lang_fallback=save_lang_fallback,tags=tags,skiptags=skiptags,movies=save_movies,moviequality=save_moviequality,notags=notags)

def cmd_output_diagnostic_data(verbose):
    gamesdb = load_manifest(require_existing=True)
    output_diagnostic_data(gamesdb,verbose)

def output_diagnostic_data(sorted_gamesdb,verbose=False):
    known_languages = sorted(list(LANG_TABLE.values()))

    used_languages = []
    missing_galaxy_items = {}
    missing_md5s_expected = {}
    missing_md5s_unexpected = {}
    md5s_unexpected = {}
    extension_md5_count = {}
    extension_missing_md5_count = {}
    broken_links = {}
    strange_items = {}
    for game in sorted_gamesdb:
        game_missing_md5s_expected = {}
        game_missing_md5s_unexpected = {}
        game_md5s_unexpected = {}
        game_missing_galaxy_items = {}
        game_broken_links = []
        game_strange_items = {}
        for sub_item in game.get('available_langs') or {}:
            used_languages = list(set(used_languages + game.available_langs[sub_item]))
            for used_language in game.available_langs[sub_item]:
                if not ( used_language in known_languages):
                    info("Unknown language in manifest: " + used_language + " in game " + str(game.id) + " : " + game.title)
        for download in game.downloads + game.extras:
            if download.name:
                extension = os.path.splitext(download.name)[1].lower()
                if not extension_md5_count.get(extension):
                    extension_md5_count[extension] = 0
                if not extension_missing_md5_count.get(extension):
                    extension_missing_md5_count[extension] = 0
                if download.gog_data.get('api_downlink_fallback'):
                    game_missing_galaxy_items[download.name] = download.manualUrl
                    if not download.gog_data.get('api_downlink'):
                        game_strange_items[download.name] = download.manualUrl
                if not download.md5:
                    if extension in SKIP_MD5_FILE_EXT:
                        game_missing_md5s_expected[download.name] = download.manualUrl
                    else:
                        game_missing_md5s_unexpected[download.name] = download.manualUrl
                    extension_missing_md5_count[extension] += 1
                else:
                    if extension in SKIP_MD5_FILE_EXT:
                        game_md5s_unexpected[download.name] = download.manualUrl
                    extension_md5_count[extension] += 1
            elif not download.unreleased:
                game_broken_links.append((download.get('provisional_name'),download.manualUrl))
        if game_missing_galaxy_items:
            missing_galaxy_items[game.id] = (game.title,game_missing_galaxy_items)
        if game_missing_md5s_expected:
            missing_md5s_expected[game.id] = (game.title,game_missing_md5s_expected)
        if game_missing_md5s_unexpected:
            missing_md5s_unexpected[game.id] = (game.title,game_missing_md5s_unexpected)
        if game_md5s_unexpected:
            md5s_unexpected[game.id] = (game.title,game_md5s_unexpected)
        if game_broken_links:
            broken_links[game.id] = (game.title,game_broken_links)
        if game_strange_items:
            strange_items[game.id] = (game.title,game_strange_items)
    info('--')
    used_languages = sorted(used_languages)
    info('Languages used in your manifest:' + str(used_languages))
    info('--')
    if missing_galaxy_items:
        info("The following items are available to download on the GOG website but not the Galaxy Extras tab")
        for game_id in missing_galaxy_items:
            title, items = missing_galaxy_items[game_id]
            info("  From game: " +  title + " : " + str(game_id))
            for item_name in items:
                info("    " +  items[item_name] + " : " + item_name)
        info('--')

    if strange_items:
        info("The following items are available to download on the GOG website but not the Galaxy Extras tab and cannot generate a fallback Galaxy API link because the fully resolved website download URL does not include the (sub)-product ID")
        for game_id in strange_items:
            title, items = strange_items[game_id]
            info("  From game: " +  title + " : " + str(game_id))
            for item_name in items:
                info("    " +  items[item_name] + " : " + item_name)
        info('--')

    if broken_links:
        info("The following items are (theoretically) available to download on the GOG website but have broken links that stop them being downloaded")
        for game_id in broken_links:
            title, items = broken_links[game_id]
            info("  From game: " +  title + " : " + str(game_id))
            for (provisional_name,manualURL) in items:
                info("    " +  manualURL + " : " + provisional_name)
        info('--')
    if md5s_unexpected:
        info("The following items unexpectedly for their type have MD5s available:")
        for game_id in md5s_unexpected:
            title, items = md5s_unexpected[game_id]
            info("  From game: " +  title + " : " + str(game_id))
            for item_name in items:
                info("    " +  items[item_name] + " : " + item_name)
        info('--')
    if missing_md5s_unexpected:
        info("The following item unexpectedly for their type do not have MD5s available")
        for game_id in missing_md5s_unexpected:
            title, items =missing_md5s_unexpected[game_id]

            info("  From game: " +  title + " : " + str(game_id))
            for item_name in items:
                    info("    " +  items[item_name] + " : " + item_name)
        info('--')

    if verbose and missing_md5s_expected:
        info("The following item expectedly for their type do not have MD5s available")
        for game_id in missing_md5s_expected:
            title, items =missing_md5s_expected[game_id]

            info("  From game: " +  title + " : " + str(game_id))
            for item_name in items:
                    info("    " +  items[item_name] + " : " + item_name)
        info('--')
    info('Extension MD5 count:' + str(extension_md5_count))
    info('Extension Missing MD5 count:' + str(extension_missing_md5_count))



def cmd_import(src_dir, dest_dir,os_list,lang_list,skipextras,skipids,ids,skipgalaxy,skipstandalone,skipshared,destructive,lang_fallback=None):
    """Recursively finds all files within root_dir and compares their MD5 values
    against known md5 values from the manifest.  If a match is found, the file will be copied
    into the game storage dir.
    """
    if destructive:
        stringOperation = "move"
        stringOperationP = "moving"
    else:
        stringOperation = "copy"
        stringOperationP = "copying"
    gamesdb = load_manifest(require_existing=True)
    selected_ids = resolve_ids_and_report(gamesdb, ids, '-ids') if ids else None       # the games that -ids means ...
    skipped_ids = resolve_ids_and_report(gamesdb, skipids, '-skipids') if skipids else set()   # ... and -skipids

    info("collecting md5 data out of the manifest")
    size_info = {} #holds dicts of entries with size as key
    #md5_info = {}  # holds tuples of (title, filename) with md5 as key

    valid_langs = []
    for lang in lang_list:
        valid_langs.append(LANG_TABLE[lang])

    for game in gamesdb:
        try:
            _ = game.galaxyDownloads
        except AttributeError:
            game.galaxyDownloads = []

        try:
            a = game.sharedDownloads
        except AttributeError:
            game.sharedDownloads = []

        try:
            _ = game.folder_name
        except AttributeError:
            game.folder_name = game.title

        downloads = game.downloads
        galaxyDownloads = game.galaxyDownloads
        sharedDownloads = game.sharedDownloads
        extras = game.extras

        if skipgalaxy:
            galaxyDownloads = []
        if skipstandalone:
            downloads = []
        if skipshared:
            sharedDownloads = []
        if skipextras:
            extras = []


        if selected_ids is not None and game.id not in selected_ids:
            continue
        if game.id in skipped_ids:
            continue
        fallback_name = LANG_TABLE[lang_fallback] if lang_fallback else None
        language_ok = set(id(x) for x in (filter_languages(downloads, valid_langs, fallback_name) + filter_languages(galaxyDownloads, valid_langs, fallback_name)
                                          + filter_languages(sharedDownloads, valid_langs, fallback_name)))
        for game_item in downloads+galaxyDownloads+sharedDownloads:
            if game_item.md5 is not None:
                if id(game_item) in language_ok:
                    if os_selected(game_item, os_list):
                        try:
                            md5_info = size_info[game_item.size]
                        except KeyError:
                            md5_info = {}
                        try:
                            items = md5_info[game_item.md5]
                        except Exception:
                            items = {}
                        try:
                            entry = items[(game.folder_name,game_item.name)]
                        except Exception:
                            entry = game_item
                        items[(game.folder_name,game_item.name)] = entry
                        md5_info[game_item.md5] = items
                        size_info[game_item.size] = md5_info
        #Note that Extras currently have unusual Lang / OS entries that are also accepted.
        valid_langs_extras = valid_langs + ['']
        valid_os_extras = os_list + ['extra']
        for extra_item in extras:
            if extra_item.md5 is not None:
                if extra_item.lang in valid_langs_extras:
                    if extra_item.os_type in valid_os_extras:
                        try:
                            md5_info = size_info[extra_item.size]
                        except KeyError:
                            md5_info = {}
                        try:
                            items = md5_info[extra_item.md5]
                        except Exception:
                            items = {}
                        try:
                            entry = items[(extra_item.folder_name,extra_item.name)]
                        except Exception:
                            entry = extra_item
                        items[(game.folder_name,extra_item.name)] = entry
                        md5_info[extra_item.md5] = items
                        size_info[extra_item.size] = md5_info

    info("searching for files within '%s'" % src_dir)
    file_list = []
    for (root, dirnames, filenames) in os.walk(src_dir):
        for f in filenames:
            if (os.extsep + f.rsplit(os.extsep,1)[1]).lower() not in SKIP_MD5_FILE_EXT: #Need to extend this to cover tar.gz too
                file_list.append(os.path.join(root, f))

    info("comparing md5 file hashes")
    for f in file_list:
        fname = os.path.basename(f)
        info("calculating filesize for '%s'" % fname)
        s = os.path.getsize(f)
        if s in size_info:
            info("calculating md5 for '%s'" % fname)
            md5_info = size_info[s]
            h = hashfile(f)
            if h in md5_info:
                info('found match(es) for file %s with size [%s] and MD5 [%s]' % (fname,s, h))
                items = md5_info[h]
                for (folder_name,file_name) in items:
                    unsafe = unsafe_file_name_reason(file_name)
                    if unsafe:
                        _report_refused_name(folder_name, file_name, unsafe)
                        continue
                    game_dest_dir = os.path.join(dest_dir, folder_name)
                    dest_file = os.path.join(game_dest_dir, file_name)
                    info('match! %s' % (dest_file))
                    if os.path.isfile(dest_file):
                        if s == os.path.getsize(dest_file) and h == hashfile(dest_file):
                            info('destination file already exists with the same size and md5 value. skipping %s.' % stringOperation)
                            run_report.count('files already in the library')
                            continue
                    info("%s to %s..." % (stringOperationP, dest_file))
                    if not os.path.isdir(game_dest_dir):
                        os.makedirs(game_dest_dir)
                    if destructive:
                        shutil.move(f, dest_file)
                    else:
                        shutil.copy(f, dest_file)
                    run_report.count('files imported', 1, s)
                    entry = items[(folder_name,file_name)]
                    changed = False
                    try:
                        if entry.force_change == True:
                            entry.has_changed = False
                            changed = True
                    except AttributeError:
                        setattr(entry,"has_changed",False)
                        changed = True
                    try:
                        if entry.old_updated != entry.updated:
                            entry.old_updated = entry.updated
                            changed = True
                    except AttributeError:
                        setattr(entry,"updated",None)
                        setattr(entry,"old_updated",None)
                        changed = True
                    try:
                        if entry.prev_verified == False:
                            entry.prev_verified = True # This isn't guaranteed to actually be the file but anything that makes it this far will pass the verify check anyway
                            changed = True
                    except AttributeError:
                        setattr(entry,"prev_verified",True)
                        changed = True
                    if changed:
                        save_manifest(gamesdb)

# ---------------------------------------------------------------------------------------------
# cmd_download and its helpers
#
# Refactoring: cmd_download used to be a single ~925 line function with nested closures. It is now
# a short orchestrator that calls the helpers below. Behaviour, log messages and file effects are
# unchanged (see CHANGELOG.md for the few intended differences).
#
#   selection / bookkeeping   _select_download_items, _index_items_by_title, _clean_work_dir
#   per game                  _process_download_item -> _item_download_lists, _write_info_file,
#                             _write_serial_file, _download_item_images, _queue_item_downloads
#   download worker threads   _download_worker -> _prepare_download_file (-> _preallocate),
#                             _download_with_chunk_verification / _download_without_chunk_verification
#                             (-> _download_ioloop), _report_progress
#   finishing                 _finish_provisional_downloads, _remove_empty_subdirs
# ---------------------------------------------------------------------------------------------

# Characters no file name may contain on at least one of Linux, Windows and macOS (Linux: "/" and NUL; Windows: < > : " / \\ | ? * and the control characters;
# macOS: ":" and "/"). The goal is a library that can be copied between the three systems, so a name with any of them is refused everywhere.
UNSAFE_NAME_CHARS = '<>:"/\\|?*'
# Windows treats these as devices, with or without an extension ("con.txt", "NUL.tar.gz"); COM and LPT also with the superscript digits 1, 2, 3.
WINDOWS_DEVICE_NAMES = frozenset(['CON', 'PRN', 'AUX', 'NUL', 'CONIN$', 'CONOUT$'] +
                                 ['%s%s' % (device, digit) for device in ('COM', 'LPT') for digit in '123456789\u00b9\u00b2\u00b3'])
# A file system takes 255 bytes for a name (ext4 counts bytes, APFS characters, NTFS UTF-16 units; 255 bytes of UTF-8 fit all three) and '.xml' is added to the name of a
# MD5 XML file, so a longer name than 251 bytes is refused. A name that is made shorter gets 240 bytes: room for the "(1)" that the duplicate rules add.
MAX_FILE_NAME_BYTES = 251
SHORTEN_FILE_NAME_TO = 240


def _name_bytes(name):
    return len(name.encode('utf-8', 'replace'))


def _printable_name(name):
    """The name for a message: control characters shown as \\xNN so that they cannot garble the console or the log."""
    return ''.join(c if (ord(c) >= 32 and ord(c) != 127) else '\\x%02x' % ord(c) for c in name)


def path_escape_reason(name):
    """None if name is one file name inside a folder (it may still be a bad file name); otherwise why it is not: empty, '.', '..' or with a path separator."""
    if name in ('', '.', '..'):
        return "the name is '%s'" % name
    if '/' in name or '\\' in name:
        return 'the name contains a path separator'
    return None


def unsafe_file_name_reason(name):
    """None if name can be used as the name of one file on Linux, Windows and macOS alike; otherwise a short text that says why not.
    A file name comes from the download address the server sent (unquote() turns '%2F' into '/'), so it is checked before it is joined to a folder."""
    reason = path_escape_reason(name)
    if reason:
        return reason
    bad = sorted(set(c for c in name if c in UNSAFE_NAME_CHARS or ord(c) < 32 or ord(c) == 127))
    if bad:
        return 'the name contains a character that is not allowed in file names: %s' % ' '.join(_printable_name(c) for c in bad)
    if name[-1] in ' .':
        return 'the name ends with a space or a dot (Windows drops it)'
    if name.split('.')[0].rstrip(' ').upper() in WINDOWS_DEVICE_NAMES:
        return 'the name is a reserved device name on Windows'
    if _name_bytes(name) > MAX_FILE_NAME_BYTES:
        return 'the name is longer than %d bytes' % MAX_FILE_NAME_BYTES
    return None


def _shorten_file_name(name):
    """A name longer than MAX_FILE_NAME_BYTES, made SHORTEN_FILE_NAME_TO bytes long: the start of the name, '~' and 8 characters of a hash of the whole name (so two long names
    that start alike stay different), and the extension (kept when it is 16 bytes or less). Never cuts inside a character."""
    root, ext = os.path.splitext(name)
    if _name_bytes(ext) > 16:
        root, ext = name, ''
    room = SHORTEN_FILE_NAME_TO - _name_bytes(ext) - 9
    start = root.encode('utf-8', 'replace')[:room].decode('utf-8', 'ignore')
    return start + '~' + hashlib.sha1(name.encode('utf-8', 'replace')).hexdigest()[:8] + ext


def portable_file_name(name):
    """The name that file gets in the manifest and on disk: every character that unsafe_file_name_reason refuses becomes '_' (a path separator too, so '../x.exe' becomes '.._x.exe'),
    a trailing space or dot is dropped, a name that is empty or only dots becomes '_', a Windows device name gets a '_' in front ('CON.txt' -> '_CON.txt') and a name that is too long
    is shortened. A name that is fine is returned as it is, and the result of this function is always fine (so doing it twice changes nothing)."""
    out = ''.join('_' if (c in UNSAFE_NAME_CHARS or ord(c) < 32 or ord(c) == 127) else c for c in name).rstrip(' .') or '_'
    if out.split('.')[0].rstrip(' ').upper() in WINDOWS_DEVICE_NAMES:
        out = '_' + out
    if _name_bytes(out) > MAX_FILE_NAME_BYTES:
        out = _shorten_file_name(out)
    return out


def _unique_portable_name(candidate, taken):
    """candidate, or candidate with "(1)", "(2)", ... as the duplicate rules add it, until its lower-case form is not in taken (file systems of Windows and macOS ignore case)."""
    if candidate.lower() not in taken:
        return candidate
    root, ext = os.path.splitext(candidate)
    count = 0
    while True:
        count += 1
        numbered = portable_file_name(numbered_name(root, ext, count))
        if numbered.lower() not in taken:
            return numbered


def _game_files(game):
    """All file entries of a manifest game: installers, Galaxy, shared and extras (entries of an old manifest may lack some of the lists)."""
    return [f for key in ('downloads', 'galaxyDownloads', 'sharedDownloads', 'extras') for f in (game.get(key) or [])]


def migrate_unsafe_file_names(gamesdb):
    """Give every file of the manifest whose name is not portable (unsafe_file_name_reason) the name portable_file_name makes of it, and return how many. No network, no file is touched:
    the old name goes into old_name (unless a rename is already waiting there), so the next download, verify or clean renames the file on disk with the usual rename handling, and into
    name_from_server. A new name that another file of the game already has gets "(1)" and so on. A second run finds nothing."""
    migrated = 0
    for game in gamesdb:
        files = _game_files(game)
        taken = set(f.name.lower() for f in files if f.get('name') and unsafe_file_name_reason(f.name) is None)
        for f in files:
            name = f.get('name')
            if not name or unsafe_file_name_reason(name) is None:
                continue
            new = _unique_portable_name(portable_file_name(name), taken)
            taken.add(new.lower())
            info('  -> %s: file name "%s" is not portable, stored as "%s"' % (game.get('title'), _printable_name(name), new))
            if f.get('old_name') is None:
                f.old_name = name
            if not f.get('name_from_server'):
                f.name_from_server = name
            f.name = new
            migrated += 1
    return migrated


def _report_refused_name(folder, name, reason):
    """One warning and one entry in the run summary for a file whose name is refused; the caller skips the file."""
    shown = _printable_name(name)
    warn('     refused    %s (%s); run update to give it a portable name' % (shown, reason))
    run_report.fail('%s/%s' % (folder, shown), 'refused, ' + reason)


UNSAFE_XML_NAME_MESSAGE = ("The MD5 XML data of {count} file(s) was not saved because the file name is not portable (run update to give them portable names): {items}.")


def _md5_xml_name_ok(name):
    """True if the MD5 XML file of this file can be written; otherwise the name is collected for one combined warning."""
    if unsafe_file_name_reason(name) is None:
        return True
    note_summarised('md5 xml unsafe name', name, UNSAFE_XML_NAME_MESSAGE)
    return False


UNSAFE_XML_FOLDER_MESSAGE = ("The MD5 XML data of {count} folder(s) was not saved because the folder name is not portable (the game folder, or the operating system or language folder): {items}.")


def _md5_xml_folder_ok(folder_name):
    """True if this name can be a folder of the MD5 XML tree (game folder, operating system, language); otherwise it is collected for one combined warning."""
    if unsafe_file_name_reason(folder_name) is None:
        return True
    note_summarised('md5 xml unsafe folder', folder_name, UNSAFE_XML_FOLDER_MESSAGE)
    return False


def _game_folder_name(slug, suffix=''):
    """The folder of a game in the library: the slug GOG sends (letters, digits and '_' in practice) plus the suffix for movies and duplicate titles, made portable the way a file name is.
    A folder that was named otherwise before is renamed by the existing rename handling (old_folder_name), as for any other change of the folder name."""
    wanted = slug + suffix
    folder = portable_file_name(wanted)
    if folder != wanted:
        warn('game folder name "%s" is not portable, stored as "%s"' % (_printable_name(wanted), folder))
    return folder


# Windows refuses a path of 260 characters or more (MAX_PATH, the last one is the terminating NUL) unless long path support is switched on.
WINDOWS_PATH_LIMIT = 259
LONG_PATH_MESSAGE = ("{count} file(s) need a path longer than %d characters. Windows refuses to write such a path unless long path support is on (registry value LongPathsEnabled = 1 under "
                     "HKLM\\SYSTEM\\CurrentControlSet\\Control\\FileSystem) or the library folder has a shorter path. The download is tried anyway: {items}." % WINDOWS_PATH_LIMIT)


def _windows_path_limit_in_effect():
    """True on Windows when long path support is not switched on (or cannot be read), so that a path over WINDOWS_PATH_LIMIT characters would be refused; False everywhere else."""
    if sys.platform != 'win32':
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'SYSTEM\CurrentControlSet\Control\FileSystem') as key:
            return winreg.QueryValueEx(key, 'LongPathsEnabled')[0] != 1
    except (ImportError, OSError):
        return True


# ---------------------------------------------------------------------------------------------
# Languages: the table at the top holds the names GOG uses; the config file can add more
# ---------------------------------------------------------------------------------------------
LANGUAGE_CODE_PATTERN = re.compile(r'[a-z][a-z0-9_]{0,15}\Z')


def load_extra_languages(parser, existing, path=None):
    """{code: name} of the [languages] section of the config file ("code = name"), checked against the languages that exist (`existing`, code -> name).
    Raises ConfigError for an entry that cannot be used: a code that is not 1-16 lower-case letters, digits or _ (starting with a letter), a code that is a built-in one with another
    name, a name that has another code already, a name that cannot be a folder name (the MD5 XML tree has a folder per language). An empty value means "not set"."""
    path = path or user_config_path()
    extra = {}
    if parser is None or not parser.has_section('languages'):
        return extra
    names = dict((name, code) for code, name in existing.items())
    for code, text in parser.items('languages'):
        name = text.strip()
        if not name:
            continue

        def fail(why):
            raise ConfigError('config file %s: [languages] %s = %s: %s' % (path, code, name, why))
        if not LANGUAGE_CODE_PATTERN.match(code):
            fail('the code must be 1 to 16 lower-case letters, digits or _, starting with a letter')
        if existing.get(code) == name:
            continue                                      # the same as the built-in entry: nothing to add
        if code in existing:
            fail("'%s' is a built-in code (%s); choose another code" % (code, existing[code]))
        reason = unsafe_file_name_reason(name)
        if reason:
            fail('%s (the name is also used as a folder name)' % reason)
        if name in names:
            fail("this name has the code '%s' already" % names[name])
        extra[code] = name
        names[name] = code
    return extra


try:
    EXTRA_LANGUAGES = load_extra_languages(USER_CONFIG_PARSER, LANG_TABLE)
except ConfigError as _config_error:
    EXTRA_LANGUAGES = {}                                # as for a bad setting: no exit here, the program stops when it starts (exit_if_config_error)
    CONFIG_ERROR = str(_config_error)                   # (a bad setting leaves no parser, so this cannot overwrite the error of a setting)
LANG_TABLE.update(EXTRA_LANGUAGES)
VALID_LANG_TYPES.extend(code for code in EXTRA_LANGUAGES)       # the same list object: whoever holds it sees the new codes


def unknown_language_names(gamesdb):
    """{language name: [game titles]} for every language name in the manifest (what GOG offers for a game: available_langs) that is not in LANG_TABLE.
    Files in such a language are never downloaded: filter_downloads only keeps the languages that have a code."""
    known = set(LANG_TABLE.values())
    found = {}
    for game in gamesdb:
        for names in (game.get('available_langs') or {}).values():
            for name in names or []:
                if isinstance(name, str) and name not in known:
                    titles = found.setdefault(name, [])
                    if game.get('title') not in titles:
                        titles.append(game.get('title'))
    return found


UNKNOWN_LANGUAGE_MESSAGE = ("GOG offers files in {count} language name(s) that this program does not know, so those files are not downloaded: {items}. To use one, add a line "
                            "'code = name' (the name as shown here) under [languages] in the config file, then use the code with -lang.")


def note_unknown_languages(gamesdb):
    """One combined warning for the language names of the manifest that are not in LANG_TABLE (see unknown_language_names)."""
    for name, titles in unknown_language_names(gamesdb).items():
        where = 'in %s' % titles[0] if len(titles) == 1 else 'in %d games, e.g. %s' % (len(titles), sorted(titles, key=lambda t: str(t).lower())[0])
        note_summarised('unknown language', '"%s" (%s)' % (_printable_name(name), where), UNKNOWN_LANGUAGE_MESSAGE)


def _display_name(path):
    """'game folder/file' for messages and the run summary."""
    return "%s/%s" % (os.path.basename(os.path.dirname(path)), os.path.basename(path))


def _megs(b):
    return '%.1fMB' % (b / float(1024**2))

def _gigs(b):
    return '%.2fGB' % (b / float(1024**3))


class _DownloadJob(object):
    """State shared by the pieces of one cmd_download run.
    Refactoring: these used to be local variables of cmd_download captured by its nested functions."""
    def __init__(self, session, skippreallocation, downloadLimit):
        self.session = session                    # authenticated requests session (None for a dry run)
        self.skippreallocation = skippreallocation
        self.downloadLimit = downloadLimit
        self.sizes, self.rates, self.errors = {}, {}, {}
        self.transferred = {}                     # dest_file -> bytes really received from GOG in this run (for the run summary)
        self.work = Queue()                       # files still to download
        self.work_provisional = Queue()           # completed files waiting to be moved to their final place
        self.work_dict = dict()                   # dest_file -> work item, becomes self.work
        self.completed = set()                    # dest files that arrived (for the run summary)
        self.failed = set()                       # dest files that failed (for the run summary)
        self.provisional_dict = dict()            # dest_file -> work item, becomes self.work_provisional
        self.lock = threading.Lock()
        self.abort = threading.Event()            # set by a worker whose login expired: the others stop taking new files
        self.use_blake3 = False                   # Entry 42: record a BLAKE3 for each file that arrived (set by cmd_download)
        self.blake3 = {}                          # dest_file -> BLAKE3 computed by the worker, stored in the manifest by _finish_provisional_downloads


def _select_download_items(items, ids, skipids, skipfiles):
    """Apply -ids / -skipids to the manifest items (and announce -skipfiles); exits if nothing is left."""
    all_items = items          # -ids and -skipids are looked up among all games, not only among the ones left after -ids
    if ids:
        formattedIds =  ', '.join(map(str, ids))
        info("downloading id(s)/title(s): {%s}" % formattedIds)
        selected = resolve_ids_and_report(all_items, ids, '-ids')       # also reports what matches no game
        items = [item for item in items if item.id in selected]

    if skipids:
        formattedSkipIds =  ', '.join(map(str, skipids))
        info("skipping id(s)/title(s): {%s}" % formattedSkipIds)
        skipped = resolve_ids_and_report(all_items, skipids, '-skipids')
        items = [item for item in items if item.id not in skipped]

    if skipfiles:
        formattedSkipFiles = "'" + "', '".join(skipfiles) + "'"
        info("skipping files that match: {%s}" % formattedSkipFiles)

    if not items:
        if ids and skipids:
            error('no game or movie with id(s) in "{}" was found after skipping the ones with id(s) in "{}".'.format(ids, skipids))
        elif ids:
            error('no game or movie with id in "{}" was found.'.format(ids))
        elif skipids:
            error('no game or movie was found after skipping the ones with id(s) in "{}".'.format(skipids))
        else:
            error('no game or movie found')
        exit(1)
    return items


def _index_items_by_title(all_items):
    """Return a dict folder_name -> item (folder_name defaults to the title).
    Refactoring: the unused id -> item dict that used to be built here was dropped."""
    all_items_by_title = {}

    # make convenient dict with title/dirname as key
    for item in all_items:
        try:
            _ = item.folder_name
        except AttributeError:
            item.folder_name = item.title
        all_items_by_title[item.folder_name] = item
    return all_items_by_title


def _clean_work_dir(work_dir, all_items_by_title, dryrun, skip_dir=None):
    """Remove folders and files from !downloading (or !downloading/!provisional) that no longer belong to the manifest.
    skip_dir is a sub folder that is left alone (the provisional folder when cleaning !downloading).
    Refactoring: replaces two copies of the same loop."""
    if os.path.isdir(work_dir):
        info ("Cleaning up " + work_dir)
        for cur_dir in sorted(os.listdir(work_dir)):
            cur_fulldir = os.path.join(work_dir, cur_dir)
            if os.path.isdir(cur_fulldir):
                if cur_dir != skip_dir: #Leave the provisional directory alone
                    if cur_dir not in all_items_by_title:
                        #ToDo: Maybe try to rename ? Content file names will probably change when renamed (and can't be recognised by md5s as partial downloads) so maybe not wortwhile ?
                        info("Removing outdated directory " + cur_fulldir)
                        if not dryrun:
                            shutil.rmtree(cur_fulldir)
                    else:
                        # dir is valid game folder, check its files
                        game_items = _game_files(all_items_by_title[cur_dir])       # the lists of an entry from before they existed are missing: no AttributeError
                        has_unknown_filename = any(game_item.name is None and not getattr(game_item, 'unreleased', False) for game_item in game_items)
                        expected_filenames = [game_item.name for game_item in game_items if game_item.name is not None]
                        if has_unknown_filename:
                            warn("Not removing unrecognized files from %s because one or more manifest filenames are unknown" % cur_fulldir)
                        for cur_dir_file in os.listdir(cur_fulldir):
                            if os.path.isdir(os.path.join(work_dir, cur_dir, cur_dir_file)):
                                if not has_unknown_filename:
                                    info("Removing subdirectory(?!) " + os.path.join(work_dir, cur_dir, cur_dir_file))
                                    if not dryrun:
                                        shutil.rmtree(os.path.join(work_dir, cur_dir, cur_dir_file)) #There shouldn't be subdirectories here ?? Nuke to keep clean.
                            else:
                                if not has_unknown_filename and cur_dir_file not in expected_filenames:
                                    info("Removing outdated file " + os.path.join(work_dir, cur_dir, cur_dir_file))
                                    if not dryrun:
                                        os.remove(os.path.join(work_dir, cur_dir, cur_dir_file))


def _item_download_lists(item, skipextras, skipstandalone, skipgalaxy, skipshared, os_list, lang_list,lang_fallback=None):
    """Return (downloads, galaxyDownloads, sharedDownloads, extras) of a game after applying the skip flags and the os/language filters.
    The game has been through handle_game_renames (cmd_download does that first), which gives it galaxyDownloads and sharedDownloads."""
    filtered_extras = item.extras
    filtered_downloads = item.downloads
    filtered_galaxyDownloads = item.galaxyDownloads
    filtered_sharedDownloads = item.sharedDownloads

    if skipextras:
        filtered_extras = []

    if skipstandalone:
        filtered_downloads = []

    if skipgalaxy:
        filtered_galaxyDownloads = []

    if skipshared:
        filtered_sharedDownloads = []


    downloadsOS = [game_item for game_item in filtered_downloads if os_selected(game_item, os_list)]
    filtered_downloads= downloadsOS

    downloadsOS = [game_item for game_item in filtered_galaxyDownloads if os_selected(game_item, os_list)]
    filtered_galaxyDownloads = downloadsOS

    downloadsOS = [game_item for game_item in  filtered_sharedDownloads if os_selected(game_item, os_list)]
    filtered_sharedDownloads = downloadsOS


    # hold list of valid languages languages as known by gogapi json stuff
    valid_langs = []
    for lang in lang_list:
        valid_langs.append(LANG_TABLE[lang])


    fallback_name = LANG_TABLE[lang_fallback] if lang_fallback else None
    filtered_downloads = filter_languages(filtered_downloads, valid_langs, fallback_name)
    filtered_galaxyDownloads = filter_languages(filtered_galaxyDownloads, valid_langs, fallback_name)
    filtered_sharedDownloads = filter_languages(filtered_sharedDownloads, valid_langs, fallback_name)
    return filtered_downloads, filtered_galaxyDownloads, filtered_sharedDownloads, filtered_extras


def _write_info_entries(fd_info, header, entries):
    """Write one section (standalone / galaxy / shared) of the !info.txt game item list.
    Refactoring: replaces three copies of the same loop."""
    if len(entries) > 0:
        fd_info.write(header.format(lineSep))
    for game_item in entries:
        fd_info.write('        [{}] -- {}{}'.format(game_item.name, game_item.desc, lineSep))
        if game_item.version:
            fd_info.write('            version: {}{}'.format(game_item.version, lineSep))


def _write_info_file(item, item_homedir, filtered_downloads, filtered_galaxyDownloads, filtered_sharedDownloads, filtered_extras):
    """Generate and save a game info text file."""
    with ConditionalWriter(os.path.join(item_homedir, INFO_FILENAME)) as fd_info:
        fd_info.write('{0}-- {1} --{0}{0}'.format(lineSep, item.long_title))
        fd_info.write('title.......... {}{}'.format(item.title, lineSep))
        if item.genre:
            fd_info.write('genre.......... {}{}'.format(item.genre, lineSep))
        fd_info.write('game id........ {}{}'.format(item.id, lineSep))
        fd_info.write('url............ {}{}'.format(GOG_HOME_URL + item.store_url, lineSep))
        if item.rating > 0:
            fd_info.write('user rating.... {}%{}'.format(item.rating * 2, lineSep))
        if item.release_timestamp > 0:
            rel_date = datetime.datetime.fromtimestamp(item.release_timestamp).strftime('%B %d, %Y')
            fd_info.write('release date... {}{}'.format(rel_date, lineSep))
        if hasattr(item, 'gog_messages') and item.gog_messages:
            fd_info.write('{0}gog messages...:{0}'.format(lineSep))
            for gog_msg in item.gog_messages:
                fd_info.write('{0}{1}{0}'.format(lineSep, html2text(gog_msg).strip().replace("\n",lineSep)))
        fd_info.write('{0}game items.....:{0}{0}'.format(lineSep))
        _write_info_entries(fd_info, '{0}    standalone...:{0}{0}', filtered_downloads)
        _write_info_entries(fd_info, '{0}    galaxy.......:{0}{0}', filtered_galaxyDownloads)
        _write_info_entries(fd_info, '{0}    shared.......:{0}{0}', filtered_sharedDownloads)
        if len(filtered_extras) > 0:
            fd_info.write('{0}extras.........:{0}{0}'.format(lineSep))
            for game_item in filtered_extras:
                fd_info.write('    [{}] -- {}{}'.format(game_item.name, game_item.desc, lineSep))
        if item.changelog:
            fd_info.write('{0}changelog......:{0}{0}'.format(lineSep))
            fd_info.write(html2text(item.changelog).strip().replace("\n",lineSep))
            fd_info.write(lineSep)


def _write_serial_file(item, item_homedir):
    """Generate and save a game serial text file."""
    try:
        if len(item.serials) != 0:
            with ConditionalWriter(os.path.join(item_homedir, SERIAL_FILENAME)) as fd_serial:
                for key in item.serials.keys():
                    serial = item.serials[key]
                    fd_serial.write(key + ":" + lineSep + lineSep )
                    serial = serial.replace('<span>', '')
                    serial = serial.replace('</span>', lineSep)
                    serial = serial.rstrip(lineSep)
                    fd_serial.write(serial)
                    fd_serial.write(lineSep + lineSep)
    except AttributeError:
            if item.serial != '':
                with ConditionalWriter(os.path.join(item_homedir, SERIAL_FILENAME)) as fd_serial:
                    item.serial = item.serial.replace('<span>', '')
                    item.serial = item.serial.replace('</span>', lineSep)
                    fd_serial.write(item.serial)


def _image_relative_path(image_path):
    """Return a safe library-relative path for a GOG image URL/path.

    GOG supplies protocol-relative paths such as ``//images.gog.com/...``.
    The host is intentionally retained as the first directory, as in older
    library layouts. Reject traversal rather than allowing metadata to escape
    the game's ``!images`` directory.
    """
    if not isinstance(image_path, str):
        raise ValueError('invalid image path')
    image_path = image_path.lstrip('/')
    if not image_path or '\\' in image_path:
        raise ValueError('invalid image path')
    parts = image_path.split('/')
    if any(part in ('', '.', '..') for part in parts):
        raise ValueError('invalid image path')
    if re.match(r'^[A-Za-z]:', parts[0]):
        raise ValueError('invalid image path')
    return os.path.join(*parts) + '.jpg'


def _create_image_temp_file(directory):
    """Create a new, empty, uniquely named temporary file in `directory`; returns (file descriptor, path).
    Unlike tempfile.mkstemp (which makes the file private, mode 0600) it is created with the default permissions of a new file, 0666 minus the
    umask of the user, like every other file this program downloads (0.5.99). O_EXCL: an existing file or link of that name is never reused."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0)
    for _ in range(100):
        path = os.path.join(directory, '.gogrepo-image-%s.tmp' % os.urandom(8).hex())
        try:
            return os.open(path, flags, 0o666), path
        except FileExistsError:
            continue
    raise IOError('could not create a temporary image file in %s' % directory)


def _error_text(error):
    """'ValueError: the message', or only the name of the error when it has no message."""
    return '%s: %s' % (type(error).__name__, error) if str(error) else type(error).__name__


def _download_image_atomically(session, image_url, destination):
    """Download one image to a sibling temporary file and atomically install it.

    The previous destination is never removed before a complete, non-empty
    response has been written. A failed request or write therefore leaves the
    old image intact.

    The image is installed with _replace_file (0.5.99), so a cover that a viewer, an indexer or a virus scanner holds open for a moment is
    retried like every other replaced file. It gets the permissions of the image it replaces, or the default of a new file.
    """
    destination_dir = os.path.dirname(destination)
    if not os.path.isdir(destination_dir):
        os.makedirs(destination_dir)
    response = None
    temporary_path = None
    try:
        response = request(session, image_url)
        content = response.content
        if not content:
            raise IOError('image response was empty')
        fd, temporary_path = _create_image_temp_file(destination_dir)
        with os.fdopen(fd, 'wb') as output:
            output.write(content)
            output.flush()
            os.fsync(output.fileno())
        try:
            shutil.copymode(destination, temporary_path)        # keep the permissions of the image that is replaced (nothing to copy for a new one)
        except OSError:
            pass
        _replace_file(temporary_path, destination)
        temporary_path = None
        return True
    finally:
        if temporary_path and os.path.exists(temporary_path):
            try:
                os.remove(temporary_path)
            except OSError:
                warn('could not remove temporary image file %s', temporary_path)
        if response is not None:
            close = getattr(response, 'close', None)
            if close is not None:
                close()


def _prune_image_files(directory, keep_path, image_orphandir, clean_existing):
    """Remove or orphan old files below one image-key directory after replacement.

    The new image is already installed when this runs. Unknown directories and
    symlinked directories are deliberately not traversed or removed.
    """
    if not os.path.isdir(directory):
        return
    keep_path = os.path.normcase(os.path.abspath(keep_path))
    for current_dir, dirnames, filenames in os.walk(directory, topdown=False, followlinks=False):
        for filename in filenames:
            path = os.path.join(current_dir, filename)
            if os.path.normcase(os.path.abspath(path)) == keep_path:
                continue
            try:
                if clean_existing:
                    if not os.path.isdir(image_orphandir):
                        os.makedirs(image_orphandir)
                    move_with_increment_on_clash(path, os.path.join(image_orphandir, filename))
                else:
                    os.remove(path)
            except OSError:
                error('Could not remove potential old image file %s; leaving it in place', path)
                raise
        # Only remove empty real directories. Symlinks are left untouched.
        for dirname in dirnames:
            path = os.path.join(current_dir, dirname)
            if os.path.islink(path):
                continue
            try:
                os.rmdir(path)
            except OSError:
                pass


def _download_image_from_item_key(session, item, key, images_dir_name, image_orphandir, clean_existing):
    """Download one cover/background image without risking the previous copy."""
    images_key_dir_name = os.path.join(images_dir_name, key)
    relative_path = _image_relative_path(item[key])
    key_url = 'https://' + str(item[key]).lstrip('/') + '.jpg'
    destination = os.path.join(images_key_dir_name, relative_path)
    if not (os.path.isfile(destination) and os.path.getsize(destination) > 0):
        _download_image_atomically(session, key_url, destination)
    # Prune old versions only after the current destination is known to be usable.
    _prune_image_files(images_key_dir_name, destination, image_orphandir, clean_existing)
    return True


def _download_image_from_item_keys(session, item, keys, images_dir_name, image_orphandir, clean_existing,
                                   metadata_complete=False):
    """Download keyed images and prune stale keys only with complete metadata."""
    images_key_dir_name = os.path.join(images_dir_name, keys)
    images_key_orphandir_name = os.path.join(image_orphandir, keys)
    if not os.path.isdir(images_key_dir_name):
        os.makedirs(images_key_dir_name)

    mkeys = item[keys]
    valid_paths = set()
    seen_paths = set()
    all_downloads_succeeded = True
    key_dirs_to_prune = []
    for key, image_path in mkeys.items():
        leading_path = slugify(key, True)
        if not leading_path or leading_path in seen_paths:
            warn('Skipping ambiguous background image key %r', key)
            all_downloads_succeeded = False
            continue
        seen_paths.add(leading_path)
        valid_paths.add(leading_path)
        try:
            relative_path = _image_relative_path(image_path)
            key_dir = os.path.join(images_key_dir_name, leading_path)
            destination = os.path.join(key_dir, relative_path)
            key_url = 'https://' + str(image_path).lstrip('/') + '.jpg'
            if not (os.path.isfile(destination) and os.path.getsize(destination) > 0):
                _download_image_atomically(session, key_url, destination)
            # Defer pruning until every current image has been obtained. A
            # later failure must not leave a partially cleaned image set.
            key_dirs_to_prune.append((key_dir, destination, leading_path))
        except requests.HTTPError:
            error('Could not download background image %s', image_path)
            all_downloads_succeeded = False
        except Exception:
            all_downloads_succeeded = False
            raise

    # An absent key is evidence of removal only when the detail response was
    # explicitly marked complete. If any current image failed, retain all old
    # keys as well: a partial refresh must not trigger broad cleanup.
    if metadata_complete and all_downloads_succeeded:
        for key_dir, destination, leading_path in key_dirs_to_prune:
            _prune_image_files(key_dir, destination, os.path.join(images_key_orphandir_name, leading_path), clean_existing)
        for potential_old_folder in sorted(os.listdir(images_key_dir_name)):
            if potential_old_folder in valid_paths:
                continue
            potential_old_folder_path = os.path.join(images_key_dir_name, potential_old_folder)
            if os.path.islink(potential_old_folder_path):
                continue
            try:
                if clean_existing:
                    if not os.path.isdir(images_key_orphandir_name):
                        os.makedirs(images_key_orphandir_name)
                    move_with_increment_on_clash(potential_old_folder_path, images_key_orphandir_name)
                elif os.path.isdir(potential_old_folder_path):
                    shutil.rmtree(potential_old_folder_path)
                else:
                    os.remove(potential_old_folder_path)
            except OSError:
                error('Could not remove potential old image files, aborting update attempt. Please make sure folder and files are writeable and that nothing is accessing the !image folder')
                raise
    return all_downloads_succeeded


def _download_item_images(session, item, item_homedir, item_orphandir, backgrounds, covers, clean_old_images):
    """Download a game's images, preserving old copies until replacements succeed."""
    images_dir_name = os.path.join(item_homedir, IMAGES_DIR_NAME)
    image_orphandir = os.path.join(item_orphandir, IMAGES_DIR_NAME)
    if not os.path.isdir(images_dir_name):
        os.makedirs(images_dir_name)

    if backgrounds:
        try:
            bg_urls = getattr(item, 'bg_urls', None)
            complete = bool(getattr(item, 'bg_urls_complete', False))
            if bg_urls is not None and (bg_urls or complete):
                backgrounds_ok = _download_image_from_item_keys(
                    session, item, 'bg_urls', images_dir_name, image_orphandir,
                    clean_old_images, metadata_complete=complete)
                # The old singular layout is obsolete only after all current
                # backgrounds have been obtained and the metadata is complete.
                if backgrounds_ok and complete:
                    old_bg_dir = os.path.join(images_dir_name, 'bg_url')
                    if os.path.exists(old_bg_dir) and not os.path.islink(old_bg_dir):
                        if clean_old_images:
                            if not os.path.isdir(image_orphandir):
                                os.makedirs(image_orphandir)
                            move_with_increment_on_clash(old_bg_dir, image_orphandir)
                        else:
                            shutil.rmtree(old_bg_dir)
            else:
                bg_url = getattr(item, 'bg_url', '')
                if bg_url:
                    _download_image_from_item_key(session, item, 'bg_url', images_dir_name,
                                                  image_orphandir, clean_old_images)
        except KeyboardInterrupt:
            warn('Interrupted during download of background image(s)')
            raise
        except Exception as e:
            warn('Could not download background image (%s)', _error_text(e))

    if covers:
        try:
            image_url = getattr(item, 'image_url', '')
            if image_url:
                _download_image_from_item_key(session, item, 'image_url', images_dir_name,
                                              image_orphandir, clean_old_images)
        except KeyboardInterrupt:
            warn('Interrupted during download of cover image')
            raise
        except Exception as e:
            warn('Could not download cover image (%s)', _error_text(e))


def _queue_item_downloads(job, item, game_items, item_homedir, item_downloaddir, item_provisionaldir, skipfiles, all_items):
    """Check the files of one game on disk and put the ones that need (re-)downloading into job.work_dict.
    Files left in the provisional folder by an interrupted run go into job.provisional_dict instead."""
    # Populate queue with all files to be downloaded
    for game_item in game_items:
        if game_item.name is None:
            continue  # no game name, usually due to 404 during file fetch

        try:
            _ = game_item.force_change
        except AttributeError:
            game_item.force_change = False

        try:
            _ = game_item.updated
        except AttributeError:
            game_item.updated = None

        try:
            _ = game_item.old_updated
        except AttributeError:
            game_item.old_updated = None

        skipfile_skip = check_skip_file(game_item.name, skipfiles)
        if skipfile_skip:
            info('     skip       %s (matches "%s")' % (game_item.name, skipfile_skip))
            run_report.count('files skipped')
            continue

        unsafe = unsafe_file_name_reason(game_item.name)
        if unsafe:
            # refused before any path is built from it; the other files go on
            _report_refused_name(os.path.basename(item_homedir), game_item.name, unsafe)
            continue

        dest_file = os.path.join(item_homedir, game_item.name)
        downloading_file = os.path.join(item_downloaddir, game_item.name)
        provisional_file = os.path.join(item_provisionaldir,game_item.name)

        if game_item.size is None:
            warn('     unknown    %s has no size info.  skipping' % game_item.name)
            run_report.count('files skipped')
            continue

        if os.path.isfile(provisional_file):
            if os.path.isfile(dest_file):
                #I don't know how you got it here, but if you did , clean up your mess! This is not my problem. But more politely.
                warn('     error      %s has both provisional and destination file. Please remove one.' % game_item.name)
                run_report.fail(_display_name(dest_file), 'has both a provisional and a final file, remove one of them')
                continue
            else:
                info('     working    %s' % game_item.name)
                job.provisional_dict[dest_file] = (dest_file,provisional_file,game_item,all_items)
                continue


        if os.path.isfile(dest_file):
            if game_item.size != os.path.getsize(dest_file):
                warn('     fail       %s has incorrect size.' % game_item.name)
            elif game_item.force_change == True:
                warn('     fail       %s has been marked for change.' % game_item.name)
            else:
                info('     pass       %s' % game_item.name)
                run_report.count('files already up to date')
                continue  # move on to next game item

        if job.downloadLimit is not None and ((sum(job.sizes.values()) + game_item.size) > job.downloadLimit):
            info('     skip       %s (size %s would exceed download limit (%s/%s) )' % (game_item.name, _megs(game_item.size),_megs(sum(job.sizes.values())),_megs(job.downloadLimit)))
            run_report.count('files skipped (download limit)')
            continue


        if _windows_path_limit_in_effect():
            longest = max(len(os.path.abspath(path)) for path in (dest_file, downloading_file, provisional_file))
            if longest > WINDOWS_PATH_LIMIT:
                note_summarised('path too long', '%s/%s' % (os.path.basename(item_homedir), game_item.name), LONG_PATH_MESSAGE)

        info('     download   %s' % game_item.name)
        job.sizes[dest_file] = game_item.size


        job.work_dict[dest_file] = (game_item.href, game_item.size, 0, game_item.size-1, dest_file,downloading_file,provisional_file,game_item,all_items)


def _process_download_item(job, item, savedir, downloadingdir, provisionaldir, orphandir, all_items,
                           skipextras, skipstandalone, skipgalaxy, skipshared, os_list, lang_list,
                           skipfiles, covers, backgrounds, clean_old_images, dryrun, lang_fallback=None):
    """Everything cmd_download does for one game: folders, !info/!serial files, images, and queueing its files."""
    info("{%s}" % item.folder_name)
    item_homedir = os.path.join(savedir, item.folder_name)
    item_downloaddir = os.path.join(downloadingdir, item.folder_name)
    item_provisionaldir =os.path.join(provisionaldir, item.folder_name)
    item_orphandir = os.path.join(orphandir,item.folder_name)
    if not dryrun:
        if not os.path.isdir(item_homedir):
            os.makedirs(item_homedir)

    filtered_downloads, filtered_galaxyDownloads, filtered_sharedDownloads, filtered_extras = _item_download_lists(
        item, skipextras, skipstandalone, skipgalaxy, skipshared, os_list, lang_list, lang_fallback)

    if not dryrun:
        _write_info_file(item, item_homedir, filtered_downloads, filtered_galaxyDownloads, filtered_sharedDownloads, filtered_extras)
        _write_serial_file(item, item_homedir)
        _download_item_images(job.session, item, item_homedir, item_orphandir, backgrounds, covers, clean_old_images)

    _queue_item_downloads(job, item, filtered_downloads + filtered_galaxyDownloads + filtered_sharedDownloads + filtered_extras,
                          item_homedir, item_downloaddir, item_provisionaldir, skipfiles, all_items)


def _kill_response(response):
    response.close()


class _StallWatchdog(object):
    """Closes `response` if no data arrives for `timeout` seconds.

    Refactoring (CPU): the old code created, started and cancelled a new threading.Timer (a new OS thread) for
    every chunk that was received. This uses one timer thread per response, which only re-arms itself when it
    fires. Same rule as before: time spent processing a chunk (pause()..resume()) does not count as waiting."""
    def __init__(self, response, timeout):
        self.response, self.timeout = response, timeout
        self.last, self.paused, self.stopped = time.monotonic(), False, False
        self.timer = None
        self._arm(timeout)

    def _arm(self, delay):
        self.timer = threading.Timer(delay, self._check)
        self.timer.daemon = True
        self.timer.start()

    def _check(self):
        if self.stopped:
            return
        idle = time.monotonic() - self.last
        if self.paused:
            self._arm(self.timeout)
        elif idle < self.timeout:
            self._arm(self.timeout - idle)
        else:
            _kill_response(self.response)

    def pause(self):
        self.paused = True

    def resume(self):
        self.last, self.paused = time.monotonic(), False

    def stop(self):
        self.stopped = True
        if self.timer is not None:
            self.timer.cancel()


def _download_ioloop(job, tid, path, response, out):
    """Copy the body of a ranged response into the open file `out`; returns the number of bytes written."""
    # Refactoring: was the closure 'ioloop' inside cmd_download.
    #info("Entering I/O Loop - " + path)
    sz, t0 = True, time.time()
    dlsz = 0
    watchdog = _StallWatchdog(response, HTTP_TIMEOUT)
    try:
        for chunk in response.iter_content(chunk_size=DOWNLOAD_CHUNK_SIZE):
            watchdog.pause()
            if (chunk):
                t = time.time()
                out.write(chunk)
                sz, dt, t0 = len(chunk), t - t0, t
                dlsz = dlsz + sz
                with job.lock:
                    job.sizes[path] -= sz
                    job.transferred[path] = job.transferred.get(path, 0) + sz
                    job.rates.setdefault(path, []).append((tid, (sz, dt)))
            watchdog.resume()
    except (requests.exceptions.ConnectionError,requests.packages.urllib3.exceptions.ProtocolError) as e:
        error("server response issue while downloading content for %s" % (path))
    except (requests.exceptions.ChunkedEncodingError) as e:
        error("Encoding Error In Chunk for %s" %  (path))
    finally:
        watchdog.stop()
        close = getattr(response, 'close', None)
        if close is not None:
            close()
    #info("Exiting I/O Loop - " + path)
    return dlsz


def _preallocate(downloading_path, compat_downloading_path, sz, create, windows_fs_path):
    """Reserve disk space for a download where the file system supports it.

    create=True preallocates a new file (CREATE_NEW / mode "wb"), create=False grows an existing partial file.
    windows_fs_path is the path used for the Windows file system type lookup (callers differ, see _prepare_download_file).
    Refactoring: replaces three near identical copies of this logic. The Windows handle is now always initialised
    to -1, so a failure before CreateFileW returns can no longer raise UnboundLocalError in the error handler."""
    if platform.system() == "Darwin":
        #MacOS doesn't support posix.fallocate
        return
    elif platform.system() == "Windows":
        fs = get_fs_type(windows_fs_path,True)
        if fs in WINDOWS_PREALLOCATION_FS:
            preH = -1
            try:
                if create:
                    info("preallocating '%d' bytes for '%s' " % (sz,downloading_path))
                else:
                    info("increasing preallocation to '%d' bytes for '%s' " % (sz,downloading_path))
                preH = ctypes.windll.kernel32.CreateFileW(compat_downloading_path, GENERIC_READ | GENERIC_WRITE, 0, None, CREATE_NEW if create else OPEN_EXISTING, 0, None)
                if preH==-1:
                    warn("could not get filehandle")
                    raise OSError()
                c_sz = ctypes.wintypes.LARGE_INTEGER(sz)
                ctypes.windll.kernel32.SetFilePointerEx(preH,c_sz,None,FILE_BEGIN)
                ctypes.windll.kernel32.SetEndOfFile(preH)
                ctypes.windll.kernel32.CloseHandle(preH)
            except Exception:
                warn("preallocation failed")
                warn("The handled exception was:")
                log_exception('')
                warn("End exception report.")
                if preH != -1:
                    warn('failed - closing outstanding handle')
                    ctypes.windll.kernel32.CloseHandle(preH)
    else:
        fs = get_fs_type(downloading_path)
        if fs.lower() in POSIX_PREALLOCATION_FS:
            if create:
                info("attempting preallocating '%d' bytes for '%s' using posix_fallocate " % (sz,downloading_path))
            else:
                info("increasing preallocation to '%d' bytes for '%s' using posix_fallocate " % (sz,downloading_path))
            with open(downloading_path, "wb" if create else "r+b") as f:
                try:
                    os.posix_fallocate(f.fileno(),0,sz)
                except Exception:
                    warn("posix preallocation failed")


def _fit_partial_file(job, downloading_path, compat_downloading_path, sz, windows_fs_path):
    """Make an existing partial download exactly sz bytes: truncate it if too large, preallocate if too small."""
    file_sz = os.path.getsize(downloading_path)
    if file_sz > sz:  # if needed, truncate file if ours is larger than expected size
        with open_notrunc(downloading_path) as f:
            f.truncate(sz)
    if file_sz < sz: #preallocate extra space
        if not job.skippreallocation:
            _preallocate(downloading_path, compat_downloading_path, sz, False, windows_fs_path)


def _prepare_download_file(job, path, downloading_path, provisional_path, sz):
    """Create the folders for a download and get its working file into shape: reuse the existing file or
    a partial download (truncate / preallocate it), or preallocate a new one."""
    dest_dir = os.path.dirname(path)
    downloading_dir = os.path.dirname(downloading_path)
    provisional_dir = os.path.dirname(provisional_path)
    compat_downloading_path = process_path(downloading_path)
    with job.lock:
        if not os.path.isdir(dest_dir):
            os.makedirs(dest_dir)
        if not os.path.isdir(downloading_dir):
            os.makedirs(downloading_dir)
        if not os.path.isdir(provisional_dir):
            os.makedirs(provisional_dir)
        if (os.path.exists(path)):
            info("moving existing file '%s' to '%s' for downloading " % (path,downloading_path))
            shutil.move(path,downloading_path)
            # Note: the Windows file system lookup uses the \\?\ style path for a moved file but the plain path for a partial file.
            _fit_partial_file(job, downloading_path, compat_downloading_path, sz, compat_downloading_path)
        else:
            if (os.path.exists(downloading_path)):
                _fit_partial_file(job, downloading_path, compat_downloading_path, sz, downloading_path)
            else:
                if not job.skippreallocation:
                    _preallocate(downloading_path, compat_downloading_path, sz, True, downloading_path)


def _download_with_chunk_verification(job, tid, href, path, downloading_path, sz, chunk_tree):
    """Verify the working file chunk by chunk against GOG's MD5 data and re-download only the chunks that differ.
    Returns True if every chunk is good afterwards."""
    succeed = False
    name = chunk_tree.attrib['name']
    expected_size = int(chunk_tree.attrib['total_size'])
    if (expected_size != sz):
        with job.lock:
            warn("XML verification data size does not match manifest size for %s. manifest %d, received %d, skipping. "
                  % (name, sz, expected_size))
    else:
        expected_no_of_chunks = int(chunk_tree.attrib['chunks'])
        actual_no_of_chunks = len(list(chunk_tree))
        if (expected_no_of_chunks != actual_no_of_chunks):
            with job.lock:
                warn("XML verification chunk data for %s is not sane skipping." % name)
        else:
            succeed = True
            for elem in list(chunk_tree):
                method = elem.attrib["method"]
                if (method != "md5"):
                    warn("XML chunk verification method for %s is not md5. skipping. " %name)
                    succeed = succeed and False
                else:
                    start = int(elem.attrib["from"])
                    end =   int(elem.attrib["to"])
                    se = start,end
                    md5 = elem.text
                    with open_notruncwrrd(downloading_path) as out:
                        valid = hashstream(out,start,end) == md5
                        if (valid):
                            with job.lock:
                                job.sizes[path] -= (end - start)+1
                        else:
                            retries = HTTP_RETRY_COUNT
                            downloadSegmentSuccess = False
                            while (not downloadSegmentSuccess and retries >= 0):
                                try:
                                    response = request(job.session,href, byte_range=(start,end),stream=True)
                                    hdr = response.headers['Content-Range'].split()[-1]
                                    if hdr != '%d-%d/%d' % (start, end, sz):
                                        with job.lock:
                                            error("chunk request has unexpected Content-Range. "
                                                  "expected '%d-%d/%d' received '%s'. skipping."
                                                  % (start, end, sz, hdr))
                                            succeed = succeed and False
                                            retries = -1
                                    else:
                                        out.seek(start)
                                        assert out.tell() == start
                                        dlsz = _download_ioloop(job, tid, path, response, out)
                                        if (dlsz == (end - start)+1 and out.tell() == end + 1):
                                            downloadSegmentSuccess= True;
                                            succeed = succeed and True
                                        else:
                                            with job.lock:
                                                job.sizes[path] += dlsz
                                            if (retries > 0):
                                                wait = _jittered(HTTP_RETRY_DELAY)
                                                warn("failed to download %s, byte_range=%s (%d retries left) -- will retry in %ss..." % (os.path.basename(path), str(se),retries,_seconds_text(wait)))
                                                time.sleep(wait)     # as the plain download loop does (this one does not hold job.lock meanwhile)
                                            else:
                                                error("failed to download %s, byte_range=%s" % (os.path.basename(path), str(se)))
                                                succeed = succeed and False;
                                        retries = retries -1
                                except requests.HTTPError as e:
                                    with job.lock:
                                        error("failed to download %s, byte_range=%s" % (os.path.basename(path), str(se)))
                                        succeed = succeed and False
                                        retries = -1
                                except Exception as e:
                                     with job.lock:
                                        warn("The unhandled exception was:")
                                        log_exception('')
                                        warn("End exception report.")
                                        raise
    return succeed


def _download_without_chunk_verification(job, tid, href, path, downloading_path, sz, start, end):
    """Download the whole byte range [start, end] into the working file (used when GOG has no MD5 data for the file).
    Returns True on success."""
    succeed = False
    with open_notrunc(downloading_path) as out:
        se = start, end
        retries = HTTP_RETRY_COUNT
        downloadSuccess = False
        while ((not downloadSuccess) and retries >= 0):
            try:
                response = request(job.session,href, byte_range=(start,end),stream=True)
                hdr = response.headers['Content-Range'].split()[-1]
                if hdr != '%d-%d/%d' % (start, end, sz):
                    with job.lock:
                        error("chunk request has unexpected Content-Range. "
                              "expected '%d-%d/%d' received '%s'. skipping."
                              % (start, end, sz, hdr))
                        succeed = False
                        retries = -1
                    close = getattr(response, 'close', None)
                    if close is not None:
                        close()
                else:
                    out.seek(start)
                    assert out.tell() == start
                    dlsz = _download_ioloop(job, tid, path, response, out)
                    if (dlsz == (end - start)+1 and out.tell() == end + 1):
                        downloadSuccess= True;
                        succeed = True
                    else:
                        wait = _jittered(HTTP_RETRY_DELAY)
                        with job.lock:
                            job.sizes[path] += dlsz
                            if retries > 0:
                                warn("failed to download %s, byte_range=%s (%d retries left) -- will retry in %ss..." % (os.path.basename(path), str(se), retries, _seconds_text(wait)))
                            else:
                                error("failed to download %s, byte_range=%s" % (os.path.basename(path), str(se)))
                                succeed = False
                            retries -= 1
                        if retries >= 0:
                            time.sleep(wait)
            except requests.HTTPError as e:
                error("failed to download %s, byte_range=%s" % (os.path.basename(path), str(se)))
                succeed = False
                retries = -1
            except Exception as e:
                 with job.lock:
                    warn("The unhandled exception was:")
                    log_exception('')
                    warn("End exception report.")
                    raise
    return succeed


def _download_blake3(item, file_path):
    """Entry 42: the BLAKE3 of a file that has just arrived, or None if there is nothing to record (the caller keeps the download either way).
    The same rule as in verify: a baseline only exists for confirmed content. With an md5 in the manifest, md5 and BLAKE3 are computed in one read
    pass and the BLAKE3 is kept only if the md5 matches; without one (types GOG gives no md5 for), the known size must match."""
    try:
        if getattr(item, 'md5', None) is not None:
            hashes = hash_file(file_path, md5=True, blake3=True)
            if hashes['md5'] != item.md5:
                warn('no BLAKE3 recorded for %s: its md5 differs from the manifest (run verify to check it)' % os.path.basename(file_path))
                return None
            return hashes['blake3']
        size = getattr(item, 'size', None)
        if size is None or os.path.getsize(file_path) != size:
            return None
        return hash_file(file_path, md5=False, blake3=True)['blake3']
    except Exception as e:          # a failure here must never turn a good download into a failed one
        warn('no BLAKE3 recorded for %s (%s)' % (os.path.basename(file_path), e))
        return None


def _download_worker(job):
    """Main loop of a downloader thread: takes files from job.work until it is empty."""
    # Refactoring: was the closure 'worker' inside cmd_download.
    tid = threading.current_thread().ident
    while not job.abort.is_set():
        # Refactoring: was 'while not job.work.empty(): job.work.get()'. With several threads, two of them could both see one file left;
        # the second then waited in get() forever and the run never ended.
        try:
            (href, sz, start, end, path,downloading_path,provisional_path,writable_game_item,work_writable_items) = job.work.get_nowait()
        except Empty:
            break
        try:
            _prepare_download_file(job, path, downloading_path, provisional_path, sz)
            succeed = False
            response = request_head(job.session,href)
            try:
                api_downlink = writable_game_item.gog_data.api_downlink
            except (AttributeError, TypeError):
                api_downlink = None
            chunk_tree = fetch_chunk_tree(response,job.session,api_downlink)
            if (chunk_tree is not None):
                succeed = _download_with_chunk_verification(job, tid, href, path, downloading_path, sz, chunk_tree)
            else:
                succeed = _download_without_chunk_verification(job, tid, href, path, downloading_path, sz, start, end)
            if succeed and job.sizes[path]==0:
                with job.lock:
                    info("moving provisionally completed download '%s' to '%s'  " % (downloading_path,provisional_path))
                    shutil.move(downloading_path,provisional_path)
                #This should be thread safe so should be fine outside the lock, doing it after the lock so we don't add this if something went wrong.
                job.work_provisional.put((path,provisional_path,writable_game_item,work_writable_items))
                if job.use_blake3 and writable_game_item is not None:
                    # Entry 42: hashed here, in the thread, while the file is still in the disk cache and the other threads keep downloading
                    b3 = _download_blake3(writable_game_item, provisional_path)
                    if b3:
                        with job.lock:
                            job.blake3[path] = b3
            else:
                with job.lock:
                    info("not moving uncompleted download '%s', success: %s remaining bytes: %d / %d " % (downloading_path,str(succeed),job.sizes[path],sz))
                    job.failed.add(path)
                    run_report.fail(_display_name(path), "incomplete, %d of %d bytes missing" % (job.sizes[path], sz))
        except AuthExpired:
            with job.lock:
                job.abort.set()
                job.failed.add(path)
                run_report.fail(_display_name(path), "login expired, run the login command again")
        except IOError as e:
            with job.lock:
                warn("The handled exception was:")
                log_exception('')
                warn("End exception report.")
                error("! %s", path)
                job.errors.setdefault(path, []).append(e)
                job.failed.add(path)
                run_report.fail(_display_name(path), str(e) or type(e).__name__)
        except Exception as e:
             with job.lock:
                warn("The unhandled exception was:")
                log_exception('')
                warn("End exception report.")
                job.failed.add(path)
                run_report.fail(_display_name(path), "unexpected error (%s), see the messages above" % type(e).__name__)
                raise
        #debug
        #info("thread completed")
        job.work.task_done()


def _report_progress(job):
    """Detailed progress report, printed about once a second while downloading."""
    # Refactoring: was the closure 'progress' inside cmd_download.
    with job.lock:
        left = sum(job.sizes.values())
        for path, flowrates in sorted(job.rates.items()):
            flows = {}
            for tid, (sz, t) in flowrates:
                szs, ts = flows.get(tid, (0, 0))
                flows[tid] = sz + szs, t + ts
            bps = sum(szs/ts for szs, ts in list(flows.values()) if ts > 0)
            info('%10s left  %6.1fMB/s  %2d %-11s  %s' % \
                (_megs(job.sizes[path]), bps / 1024.0**2, len(flows), 'connection' if len(flows) == 1 else 'connections',
                 "%s/%s" % (os.path.basename(os.path.split(path)[0]), os.path.split(path)[1])))
        if len(job.rates) != 0:  # only update if there's change
            info('%s remaining in total' % _gigs(left))
        job.rates.clear()


def _finish_provisional_downloads(job):
    """Move completed downloads from !provisional to their final place and reset their 'needs update' flags in the manifest.
    This is done in the main thread after all downloader threads have finished."""
    wChanged = False;
    work_writable_items = None

    #Everything here would be done inside a lock so may as well process it in the main thread.
    while not job.work_provisional.empty():
        (path,provisional_path,writable_game_item,work_writable_items) = job.work_provisional.get()
        info("moving provisionally completed download '%s' to '%s'  " % (provisional_path,path))
        shutil.move(provisional_path,path)
        job.completed.add(path)
        size = getattr(writable_game_item, 'size', None) if writable_game_item is not None else None
        if path in job.provisional_dict:
            run_report.count('files recovered from an earlier run', 1, size)
        elif job.transferred.get(path, 0) > 0:
            run_report.count('files downloaded', 1, job.transferred[path])        # the data that really came from GOG
        else:                                         # marked for change, but chunk by chunk it was already right: no transfer
            run_report.count('files verified in place (nothing downloaded)', 1, size)
        if writable_game_item != None:
            try:
                _ = writable_game_item.force_change
            except AttributeError:
                writable_game_item.force_change = False
            try:
                _ = writable_game_item.updated
            except AttributeError:
                writable_game_item.updated = None
            try:
                _ = writable_game_item.old_updated
            except AttributeError:
                writable_game_item.old_updated = None
            try:
                _ = writable_game_item.prev_verified
            except AttributeError:
                writable_game_item.prev_verified = False


            if writable_game_item.force_change:
                writable_game_item.force_change = False
                writable_game_item.old_updated = writable_game_item.updated
                wChanged = True
            if writable_game_item.prev_verified:
                writable_game_item.prev_verified = False
                wChanged = True
            # Entry 42: the BLAKE3 of the file that has just arrived. A file recovered from an earlier run was not hashed by a worker: do it now.
            b3 = job.blake3.pop(path, None) if job.use_blake3 else None
            if b3 is None and job.use_blake3 and path in job.provisional_dict:
                b3 = _download_blake3(writable_game_item, path)
            if b3:
                if getattr(writable_game_item, 'blake3', None) != b3:
                    writable_game_item.blake3 = b3
                    wChanged = True
            elif getattr(writable_game_item, 'blake3', None) and job.transferred.get(path, 0) > 0:
                writable_game_item.blake3 = None     # new content came in and no new BLAKE3 could be recorded: the old one no longer describes the file
                wChanged = True
    if wChanged:
        save_manifest(work_writable_items)


def _remove_empty_subdirs(root_dir, skip_dir=None):
    """Remove empty sub folders of root_dir (except skip_dir). Failures are ignored.
    Refactoring: replaces two copies of the same loop."""
    for dir in os.listdir(root_dir):
        if dir != skip_dir:
            testdir= os.path.join(root_dir,dir)
            if os.path.isdir(testdir):
                if not os.listdir(testdir):
                    try:
                        os.rmdir(testdir)
                    except Exception:
                        pass


def cmd_download(savedir, skipextras,skipids, dryrun, ids,os_list, lang_list,skipgalaxy,skipstandalone,skipshared, skipfiles,covers,backgrounds,skippreallocation,clean_old_images,downloadLimit = None, lang_fallback=None, use_blake3=True):
    # The manifest first: a missing one stops the run here, before the token is read (it may ask for a password) or a session is made.
    items = load_manifest(require_existing=True)
    all_items = items
    downloadSession = None
    if not dryrun:
        downloadSession = makeGOGSession()
    job = _DownloadJob(downloadSession, skippreallocation, downloadLimit)
    if use_blake3 and not dryrun:
        if blake3_available():
            job.use_blake3 = True
        else:
            info('the blake3 package is not installed, so no BLAKE3 checksums are recorded for the downloads (python -m pip install blake3; -noblake3 hides this message)')


    items = _select_download_items(items, ids, skipids, skipfiles)

    _handle_game_renames_and_save(savedir, items, dryrun, manifest_items=all_items)

    all_items_by_title = _index_items_by_title(all_items)

    downloadingdir = os.path.join(savedir, DOWNLOADING_DIR_NAME)
    provisionaldir = os.path.join(downloadingdir,PROVISIONAL_DIR_NAME )
    orphandir =  os.path.join(savedir, ORPHAN_DIR_NAME)

    _clean_work_dir(downloadingdir, all_items_by_title, dryrun, skip_dir=PROVISIONAL_DIR_NAME)
    _clean_work_dir(provisionaldir, all_items_by_title, dryrun)

    # Find all items to be downloaded and push into work queue (handle_game_renames above gave every one of them folder_name, galaxyDownloads and sharedDownloads)
    for item in sorted(items, key=lambda g: g.folder_name):
        _process_download_item(job, item, savedir, downloadingdir, provisionaldir, orphandir, all_items,
                               skipextras, skipstandalone, skipgalaxy, skipshared, os_list, lang_list,
                               skipfiles, covers, backgrounds, clean_old_images, dryrun, lang_fallback)

    for work_item in job.work_dict:
        job.work.put(job.work_dict[work_item])

    for provisional_item in job.provisional_dict:
        job.work_provisional.put(job.provisional_dict[provisional_item])

    if dryrun:
        info("{} left to download".format(_gigs(sum(job.sizes.values()))))
        run_report.count('files that would be downloaded', len(job.work_dict), sum(job.sizes.values()))
        flush_summarised()      # the combined warnings (long paths, ...) belong above the summary, not after "exiting..."
        return  # bail, as below just kicks off the actual downloading

    if job.work.empty():
        if job.work_provisional.empty():
            info("nothing to download")
            flush_summarised()
            return
        # Nothing is left to download, but an interrupted earlier run had finished some files that are still in !provisional.
        info("nothing else needs downloading; moving %d completed file(s) that an earlier run left in '%s' to their place"
             % (job.work_provisional.qsize(), os.path.join(DOWNLOADING_DIR_NAME, PROVISIONAL_DIR_NAME)))
        _finish_provisional_downloads(job)
        _remove_empty_subdirs(downloadingdir, skip_dir=PROVISIONAL_DIR_NAME)
        _remove_empty_subdirs(provisionaldir)
        flush_summarised()
        return

    downloading_root_dir = os.path.join(savedir, DOWNLOADING_DIR_NAME)
    if not os.path.isdir(downloading_root_dir):
        os.makedirs(downloading_root_dir)

    provisional_root_dir = os.path.join(savedir, DOWNLOADING_DIR_NAME,PROVISIONAL_DIR_NAME)
    if not os.path.isdir(provisional_root_dir):
        os.makedirs(provisional_root_dir)

    info('-'*60)

    # process work items with a thread pool
    pool = []
    for i in range(HTTP_GAME_DOWNLOADER_THREADS):
        t = threading.Thread(target=_download_worker, args=(job,))
        t.daemon = True
        t.start()
        pool.append(t)
    try:
        while any(t.is_alive() for t in pool):
            _report_progress(job)
            time.sleep(DOWNLOAD_PROGRESS_INTERVAL)
    except KeyboardInterrupt:
        raise
    except Exception:
        with job.lock:
            warn("The unhandled exception was:")
            log_exception('')
            warn("End exception report.")
        raise

    _finish_provisional_downloads(job)
    for queued_path in job.work_dict:                       # anything that neither arrived nor was reported as failed
        if queued_path not in job.completed and queued_path not in job.failed:
            run_report.fail(_display_name(queued_path), "not downloaded (login expired, run the login command again)" if job.abort.is_set()
                            else "not downloaded (a download thread stopped unexpectedly)")

    _remove_empty_subdirs(downloading_root_dir, skip_dir=PROVISIONAL_DIR_NAME)
    _remove_empty_subdirs(provisional_root_dir)

    # Refactoring: like cmd_update, report the combined MD5 warnings now instead of only at interpreter exit
    # (where they appeared after the final "exiting..." line).
    flush_summarised()

def default_csv_delimiter():
    """The column separator the user's spreadsheet program most likely expects: ',' for English, Japanese, Chinese,
    Korean, Thai and Hebrew, ';' for the languages that write decimals with a comma (so German Excel needs ';')."""
    lang, _ = detect_lang()
    return ',' if lang in ('en', 'jp', 'cn', 'zh', 'ko', 'th', 'he') else ';'


def split_update_time(text):
    """('2026-06-23', '16:59:00'): the date and the time of an update stamp such as '2026-06-23T18:59:00+02:00', both in UTC, as a spreadsheet
    wants them (two cells that it shows the way of the computer's language: the ISO forms are understood everywhere). A stamp without a time
    zone is taken as UTC, as the program stores GOG's stamps. Something that is not a stamp comes back as the date part unchanged, with no time."""
    if text is None or text == '':
        return '', ''
    match = re.match(r'^\s*(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2}))?(?:[.,]\d+)?\s*(Z|[+-]\d{2}(?::?\d{2})?)?\s*$', str(text))
    if not match:
        return str(text), ''
    year, month, day, hour, minute, second, zone = match.groups()
    try:
        moment = datetime.datetime(int(year), int(month), int(day), int(hour), int(minute), int(second or 0))
        if zone and zone != 'Z':
            digits = zone[1:].replace(':', '')
            offset = datetime.timedelta(hours=int(digits[:2]), minutes=int(digits[2:] or 0))
            moment -= offset if zone[0] == '+' else -offset
    except (ValueError, OverflowError):
        return str(text), ''
    return moment.strftime('%Y-%m-%d'), moment.strftime('%H:%M:%S')


def cmd_export(output='gog-library.csv', savedir=None, delimiter=None):
    """Write the manifest as a CSV spreadsheet, one row per file (installers, galaxy installers, shared files and extras).
    With savedir an extra column says whether each file exists there with the right size (no checksums are computed)."""
    problem = file_write_problem(output)                  # before anything is read: a CSV file that is open in Excel cannot be written
    if problem is not None:
        error(file_write_message(output, problem))
        run_report.fail('csv', 'file cannot be written')
        return
    items = load_manifest(require_existing=True)
    delimiter = delimiter or default_csv_delimiter()
    columns = ['game id', 'title', 'media', 'folder', 'kind', 'file', 'operating system', 'language', 'version', 'size (bytes)', 'size', 'md5', 'update date', 'update time (UTC)']
    if savedir:
        columns.append('on disk')
    rows = 0
    # utf-8 with a byte order mark so that Excel shows umlauts and other special characters correctly
    try:                                                   # the check above can pass and the opening still fail (the file was opened meanwhile)
        out = open(output, 'w', encoding='utf-8-sig', newline='')
    except OSError as e:
        error(file_write_message(output, e))
        run_report.fail('csv', 'file cannot be written')
        return
    with out as f:
        writer = csv.writer(f, delimiter=delimiter)
        writer.writerow(columns)
        for item in sorted(items, key=lambda i: str(i.get('folder_name') or i.get('title') or '').lower()):
            folder = item.get('folder_name') or item.get('title')
            for kind, entries in (('standalone', item.get('downloads', [])), ('galaxy', item.get('galaxyDownloads', [])),
                                  ('shared', item.get('sharedDownloads', [])), ('extra', item.get('extras', []))):
                for entry in entries:
                    size = entry.get('size')
                    update_date, update_time = split_update_time(entry.get('updated'))
                    row = [item.get('id'), item.get('title'), 'movie' if media_of(item) == GOG_MEDIA_TYPE_MOVIE else 'game', folder, kind, entry.get('name') or '', entry.get('os_type') or '', entry.get('lang') or '',
                           entry.get('version') or '', size if size is not None else '', pretty_size(size) if isinstance(size, int) else '',
                           entry.get('md5') or '', update_date, update_time]
                    if savedir:
                        path = os.path.join(savedir, str(folder), entry.get('name') or '')
                        if not entry.get('name'):
                            row.append('')
                        elif not os.path.isfile(path):
                            row.append('no')
                        elif size is not None and os.path.getsize(path) != size:
                            row.append('wrong size')
                        else:
                            row.append('yes')
                    writer.writerow(row)
                    rows += 1
    info("wrote %d files of %d games to %s (column separator '%s')" % (rows, len(items), output, delimiter))


# ---------------------------------------------------------------------------------------------------------------------
# wishlist (entry 44): the games on the GOG wishlist are not owned, so there is nothing to download for them; this saves the list
# (titles, store links, optionally prices) and shows what changed since the last run.
# The endpoints are not officially documented: embed.gog.com/user/wishlist.json answers {"wishlist": {"<id>": true, ...}, "checksum": ...};
# api.gog.com/products/<id> has the title; api.gog.com/products/<id>/prices?countryCode=DE lists the prices per currency as
# "<amount in cents> <currency>" strings (for example "999 EUR" for 9.99 EUR).
WISHLIST_FILENAME = r'gog-wishlist.json'
WISHLIST_CSV_FILENAME = r'gog-wishlist.csv'      # what -csv without a file name writes
WISHLIST_FORMAT = 1


class WishlistError(Exception):
    pass


class PriceRefused(Exception):
    """GOG answered the price request of one product with 400. That says something about this product (not for sale, not released, no
    price for the country) or about the country; one answer cannot tell which, so the caller decides (see PRICE_REFUSALS_BEFORE_COUNTRY_ERROR)."""
    def __init__(self, text):
        Exception.__init__(self, text)
        self.text = text


PRICE_REFUSALS_BEFORE_COUNTRY_ERROR = 3     # this many refusals in a row at the start, with no price answered, mean that the country is wrong


def parse_gog_money(text):
    """('1999 EUR') -> (1999, 'EUR'): GOG writes prices as the amount in the smallest unit (cents) and the currency code. None if it is not that."""
    match = re.match(r'^\s*(-?\d+)\s+([A-Za-z]{3})\s*$', text) if isinstance(text, str) else None
    return (int(match.group(1)), match.group(2).upper()) if match else None


def choose_price(price_list, currency=None):
    """The price entry of GOG's list (one per currency) as {'currency', 'base', 'final', 'promo'} in cents, for the wanted currency or, without one,
    the first usable entry. None if there is none."""
    wanted = currency.upper() if currency else None
    for entry in price_list or []:
        base, final = parse_gog_money(entry.get('basePrice')), parse_gog_money(entry.get('finalPrice'))
        code = ((entry.get('currency') or {}).get('code') or '').upper()
        if base is None or final is None or not code or (wanted and code != wanted):
            continue
        return {'currency': code, 'base': base[0], 'final': final[0], 'promo': entry.get('promoId') or None}
    return None


def format_release_date(text):
    """The date part of GOG's release date ('2026-06-23T18:59:00+0200') as 2026-06-23, in every country. The day is the one in the text (no time zone
    conversion). Something that is not a date comes back unchanged.
    The ISO form is on purpose: a spreadsheet reads a date in the order of the computer's language, so '11/05/2026' becomes 11 May on a German
    Excel and '06/23/2026' stays text; 2026-11-05 is understood everywhere and then shown the local way."""
    match = re.match(r'^(\d{4}-\d{2}-\d{2})', text) if isinstance(text, str) else None
    return match.group(1) if match else (text or '')


def format_money(cents, currency, decimal='.'):
    return ('%d.%02d' % divmod(cents, 100)).replace('.', decimal) + ((' ' + currency) if currency else '')


def fetch_wishlist_ids(session):
    """The product ids on the wishlist of the logged-in account, as strings."""
    response = request(session, GOG_EMBED_URL + '/user/wishlist.json')
    try:
        data = response.json()
    except ValueError:
        raise WishlistError('GOG did not answer with a wishlist (the login may have expired: run the login command again)')
    wishlist = data.get('wishlist') if isinstance(data, dict) else None
    if isinstance(wishlist, list):          # an empty wishlist comes as [] and not as {} (a list of ids is accepted too)
        wishlist = {str(i): True for i in wishlist}
    if not isinstance(wishlist, dict):
        raise WishlistError('the answer of GOG has no "wishlist" list')
    ids = [str(key) for key, wanted in wishlist.items() if wanted]
    return sorted(ids, key=lambda i: (0, int(i)) if i.isdigit() else (1, i))


def fetch_wishlist_details(session, product_id):
    """{'title', 'slug', 'release_date', 'store_url'} of a product, or None if GOG does not know it (any more)."""
    try:
        data = request(session, GOG_API_URL + '/products/{}'.format(product_id), quiet_statuses=(404,)).json()
    except requests.HTTPError as e:
        if e.response is not None and e.response.status_code == 404:
            return None
        raise
    slug = data.get('slug')
    store_url = (data.get('links') or {}).get('product_card') or (('https://www.gog.com/game/' + slug) if slug else None)
    return {'title': data.get('title'), 'slug': slug, 'release_date': data.get('release_date'), 'store_url': store_url}


def fetch_wishlist_price(session, product_id, country, currency=None):
    """The price of a product (see choose_price), or None if it has none (not on sale in the store, or not for that country)."""
    try:
        data = request(session, GOG_API_URL + '/products/{}/prices'.format(product_id), args={'countryCode': country}, quiet_statuses=(400, 404),
                       no_retry_statuses=(400,)).json()
    except requests.HTTPError as e:
        status = e.response.status_code if e.response is not None else None
        if status == 404:
            return None
        if status == 400:       # GOG's answer to a country it does not know (for example UK, the code is GB), but also to some products
            body = ''
            try:
                body = e.response.text[:500]
            except Exception:
                pass
            try:                                    # GOG answers with JSON: {"_links": {...}, "message": "Product 123 not found"}
                message = json.loads(body).get('message')
                if isinstance(message, str) and message.strip():
                    body = message
            except (ValueError, AttributeError):
                pass                                # not JSON: the text itself is shown
            raise PriceRefused(printable_text(body, 120) or 'HTTP 400')
        raise
    return choose_price(((data.get('_embedded') or {}).get('prices')), currency)


def load_wishlist(path):
    """{id: entry} of the last saved wishlist, or None for a first run (no file, or one that cannot be read)."""
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
        games = data['games']
        if not isinstance(games, dict):
            raise ValueError('"games" is not a list')
        return games
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError) as e:
        warn("the saved wishlist '%s' cannot be read (%s); treating this as a first run" % (path, e))
        return None


def wishlist_changes(old, new, library_ids=()):
    """What changed between two saved wishlists ({id: entry}): lists of ids 'added', 'removed', 'now_owned' (removed and in the library),
    'cheaper' and 'dearer' (the final price in the same currency changed)."""
    library_ids = set(str(i) for i in library_ids)
    changes = {'added': [], 'removed': [], 'now_owned': [], 'cheaper': [], 'dearer': []}
    for game_id in new:
        if game_id not in old:
            changes['added'].append(game_id)
            continue
        before, after = old[game_id].get('price'), new[game_id].get('price')
        if before and after and before.get('currency') == after.get('currency') and before.get('final') != after.get('final'):
            changes['cheaper' if after['final'] < before['final'] else 'dearer'].append(game_id)
    for game_id in old:
        if game_id not in new:
            changes['removed'].append(game_id)
            if game_id in library_ids:
                changes['now_owned'].append(game_id)
    return changes


def write_wishlist_csv(path, games, library_ids, delimiter):
    decimal = ',' if delimiter == ';' else '.'          # a spreadsheet that wants ';' between columns writes decimals with a comma
    columns = ['game id', 'title', 'release date', 'store url', 'in library', 'currency', 'regular price', 'price', 'discount %', 'promo']
    with open(path, 'w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f, delimiter=delimiter)
        writer.writerow(columns)
        for game_id, game in sorted(games.items(), key=lambda kv: str(kv[1].get('title') or '').lower()):
            price = game.get('price') or {}
            discount = ''
            if price and price.get('base'):
                discount = int(round(100.0 * (price['base'] - price['final']) / price['base']))
            writer.writerow([game_id, game.get('title') or '', format_release_date(game.get('release_date')), game.get('store_url') or '',
                             'yes' if str(game_id) in library_ids else 'no', price.get('currency', ''),
                             format_money(price['base'], '', decimal) if price else '', format_money(price['final'], '', decimal) if price else '',
                             discount, price.get('promo') or ''])


def file_write_message(path, error_found):
    """The message for a file that cannot be written; on Windows a spreadsheet program that has the file open is the usual reason."""
    return ('cannot write %s (%s). If the file is open in another program, for example Excel, please close it and run the command again.'
            % (path, getattr(error_found, 'strerror', None) or error_found))


def file_write_problem(path):
    """None if the file can be written (opening it for appending changes nothing), else the OSError. A file that is open in a spreadsheet program
    is refused here (PermissionError on Windows). A file that did not exist is not left behind."""
    existed = os.path.exists(path)
    try:
        open(path, 'a').close()
    except OSError as e:
        return e
    if not existed:
        try:
            os.remove(path)
        except OSError:
            pass
    return None


def cmd_wishlist(output=WISHLIST_FILENAME, csv_output=None, prices=False, country=None, currency=None, delimiter=None):
    """Save the GOG wishlist to a JSON file and say what changed since the last run: new games, removed games (and those that are now in the
    library), and with prices the games that became cheaper or dearer. The details of a game are fetched once and kept in the file."""
    country = (country or '').strip().upper()
    if country == 'UK':
        info("'UK' is not an ISO country code; using GB")
        country = 'GB'
    if country and not re.match(r'^[A-Z]{2}$', country):
        error("-country must be a two-letter country code like DE or US (got '%s')" % country)
        run_report.fail('wishlist', 'invalid country')
        return
    price_country = country or 'US'                       # the prices need a country
    if csv_output:                                        # before anything is fetched: a CSV file that is open in Excel cannot be written
        problem = file_write_problem(csv_output)
        if problem is not None:
            error(file_write_message(csv_output, problem))
            run_report.fail('csv', 'file cannot be written')
            return
    session = makeGOGSession()
    previous = load_wishlist(output)
    try:
        ids = fetch_wishlist_ids(session)
    except (WishlistError, requests.RequestException) as e:
        error('could not read the wishlist: %s' % e)
        run_report.fail('wishlist', 'could not be read')
        return
    try:
        library_ids = set(str(g.id) for g in load_manifest())
    except Exception:                                          # the comparison with the library is a bonus
        library_ids = set()
    games = {}
    price_answers, price_refusals = 0, 0
    for game_id in ids:
        old = (previous or {}).get(game_id) or {}
        entry = dict(old) if old.get('title') else {}
        entry['id'] = game_id
        if not entry.get('title'):
            try:
                details = fetch_wishlist_details(session, game_id)
            except requests.RequestException as e:
                warn('no details for wishlist game %s: %s' % (game_id, e))
                run_report.fail(game_id, 'details not available')
                details = None
            if details is None:
                warn('GOG has no details for wishlist game %s (not in the store any more?)' % game_id)
            else:
                entry.update(details)
        if prices:
            try:
                entry['price'] = fetch_wishlist_price(session, game_id, price_country, currency)
                price_answers += 1                              # GOG answered (a price, or "none"): the country is known to be fine
            except PriceRefused as e:
                price_refusals += 1
                entry['price'] = old.get('price')               # keep what was known, so that no change is reported by mistake
                if price_answers == 0 and price_refusals >= PRICE_REFUSALS_BEFORE_COUNTRY_ERROR:
                    # nothing was answered in all these tries: the country is the likely reason, and asking for every game would not help
                    error("GOG refused the prices of the first %d games, so it probably does not accept '%s' as a country; use the two-letter ISO "
                          "code, for example GB for the United Kingdom" % (price_refusals, price_country))
                    run_report.fail('prices', 'country not accepted')
                    prices = False
                else:                                           # one game: not for sale, not released, or no price for the country
                    warn('GOG refused the price request for %s: "%s"; its price is not known' % (entry.get('title') or game_id, e.text))
                    run_report.count('prices refused by GOG')
            except requests.RequestException as e:
                warn('no price for %s: %s' % (entry.get('title') or game_id, e))
                run_report.fail(entry.get('title') or game_id, 'price not available')
                entry['price'] = old.get('price')               # keep what was known, so that no change is reported by mistake
        else:
            entry['price'] = old.get('price')
        games[game_id] = entry
    if prices and price_answers == 0 and price_refusals:      # fewer refusals than needed for the country message, and nothing answered
        warn("GOG refused every price request; if '%s' is not the country you want, give -country the two-letter code" % price_country)
        run_report.fail('prices', 'refused for every game')
    run_report.count('wishlist games', len(games))

    def name(game_id):
        return (games.get(game_id) or (previous or {}).get(game_id) or {}).get('title') or game_id

    def money(price):
        return format_money(price['final'], price['currency']) if price else 'no price'

    info('the wishlist has %d games' % len(games))
    if previous is None:
        info('first run: nothing to compare with yet')
    else:
        changes = wishlist_changes(previous, games, library_ids)
        for game_id in changes['added']:
            info('new on the wishlist: %s%s' % (name(game_id), (' (' + money(games[game_id].get('price')) + ')') if games[game_id].get('price') else ''))
        for game_id in changes['removed']:
            info('no longer on the wishlist: %s%s' % (name(game_id), ' (now in your library)' if game_id in changes['now_owned'] else ''))
        for label, key in (('cheaper', 'cheaper'), ('dearer', 'dearer')):
            for game_id in changes[key]:
                info('%s: %s -> %s (%s)' % (name(game_id), money(previous[game_id].get('price')), money(games[game_id].get('price')), label))
        if not any(changes.values()):
            info('no changes since the last run')
    # The CSV is written before the saved list is updated: if it cannot be (the file was opened in the meantime), the next run still reports the changes.
    if csv_output:
        delimiter = delimiter or default_csv_delimiter()
        try:
            write_wishlist_csv(csv_output, games, library_ids, delimiter)
        except OSError as e:
            error(file_write_message(csv_output, e))
            run_report.fail('csv', 'file cannot be written')
            return
        info("wrote %d games to %s (column separator '%s')" % (len(games), csv_output, delimiter))
    state = {'format': WISHLIST_FORMAT, 'saved': datetime.datetime.now().replace(microsecond=0).isoformat(), 'country': price_country if prices else None,
             'games': games}
    try:
        atomic_write_text(output, lambda w: json.dump(state, w, indent=2, ensure_ascii=False, sort_keys=True))
    except OSError as e:
        error(file_write_message(output, e))
        run_report.fail('wishlist', 'file cannot be written')
        return
    info("saved the wishlist to %s" % output)


def cmd_backup(src_dir, dest_dir,skipextras,os_list,lang_list,ids,skipids,skipgalaxy,skipstandalone,skipshared,lang_fallback=None):
    gamesdb = load_manifest(require_existing=True)
    selected_ids = resolve_ids_and_report(gamesdb, ids, '-ids') if ids else None       # the games that -ids means ...
    skipped_ids = resolve_ids_and_report(gamesdb, skipids, '-skipids') if skipids else set()   # ... and -skipids

    for game in gamesdb:
        try:
            _ = game.folder_name
        except AttributeError:
            game.folder_name = game.title

    info('finding all known files in the manifest')
    for game in sorted(gamesdb, key=lambda g: g.folder_name):
        touched = False

        try:
            _ = game.galaxyDownloads
        except AttributeError:
            game.galaxyDownloads = []

        try:
            a = game.sharedDownloads
        except AttributeError:
            game.sharedDownloads = []


        if skipextras:
            game.extras = []

        if skipstandalone:
            game.downloads = []

        if skipgalaxy:
            game.galaxyDownloads = []

        if skipshared:
            game.sharedDownloads = []

        if selected_ids is not None and game.id not in selected_ids:
            continue
        if game.id in skipped_ids:
            continue


        downloadsOS = [game_item for game_item in game.downloads if os_selected(game_item, os_list)]
        game.downloads = downloadsOS

        downloadsOS = [game_item for game_item in game.galaxyDownloads if os_selected(game_item, os_list)]
        game.galaxyDownloads = downloadsOS

        downloadsOS = [game_item for game_item in game.sharedDownloads if os_selected(game_item, os_list)]
        game.sharedDownloads = downloadsOS


        valid_langs = []
        for lang in lang_list:
            valid_langs.append(LANG_TABLE[lang])

        fallback_name = LANG_TABLE[lang_fallback] if lang_fallback else None
        game.downloads = filter_languages(game.downloads, valid_langs, fallback_name)
        game.galaxyDownloads = filter_languages(game.galaxyDownloads, valid_langs, fallback_name)
        game.sharedDownloads = filter_languages(game.sharedDownloads, valid_langs, fallback_name)


        for itm in game.downloads + game.galaxyDownloads + game.sharedDownloads + game.extras:
            if itm.name is None:
                continue



            unsafe = unsafe_file_name_reason(itm.name)
            if unsafe:
                _report_refused_name(game.folder_name, itm.name, unsafe)
                continue

            src_game_dir = os.path.join(src_dir, game.folder_name)
            src_file = os.path.join(src_game_dir, itm.name)
            dest_game_dir = os.path.join(dest_dir, game.folder_name)
            dest_file = os.path.join(dest_game_dir, itm.name)

            if os.path.isfile(src_file):
                if itm.size != os.path.getsize(src_file):
                    warn('source file %s has unexpected size. skipping.' % src_file)
                    run_report.fail(src_file, 'source file has an unexpected size, not backed up')
                    continue
                if not os.path.isdir(dest_game_dir):
                    os.makedirs(dest_game_dir)
                if not os.path.exists(dest_file) or itm.size != os.path.getsize(dest_file):
                    info('copying to %s...' % dest_file)
                    shutil.copy(src_file, dest_file)
                    run_report.count('files copied', 1, itm.size)
                    touched = True
                else:
                    run_report.count('files already in the backup')

        # backup the info and serial files too
        if touched and os.path.isdir(dest_game_dir):
            for extra_file in [INFO_FILENAME, SERIAL_FILENAME]:
                if os.path.exists(os.path.join(src_game_dir, extra_file)):
                    shutil.copy(os.path.join(src_game_dir, extra_file), dest_game_dir)


def cmd_verify(gamedir, skipextras, skipids,  check_md5, check_filesize, check_zips, delete_on_fail, clean_on_fail, ids, os_list, lang_list, skipgalaxy,skipstandalone,skipshared, skipfiles, force_verify, permissive_change_clear,high_memory,free_tmp_space,lang_fallback=None,use_blake3=True):
    """Verifies all game files match manifest with any available md5 & file size info.

    Entry 38 - BLAKE3 (optional, needs the blake3 package; use_blake3=False switches it off): a file that passes its checks gets
    its BLAKE3 recorded in the manifest ("trust on first verify"). A later full verification (-forceverify) compares only that
    BLAKE3 - fast, and it detects changes since the file last passed. If the BLAKE3 differs and the MD5 is known, the MD5 decides
    (a matching MD5 means the recorded BLAKE3 was stale and is refreshed)."""
    item_count = 0
    missing_cnt = 0
    bad_md5_cnt = 0
    bad_size_cnt = 0
    bad_zip_cnt = 0
    del_file_cnt = 0
    clean_file_cnt = 0
    prev_verified_cnt = 0
    skip_cnt = 0
    bad_b3_cnt = 0
    b3_match_cnt = 0
    b3_recorded_cnt = 0
    b3_on = False
    if use_blake3:
        if blake3_available():
            b3_on = True
        else:
            info('the blake3 package is not installed, so no BLAKE3 checksums are recorded or compared (python -m pip install blake3; -noblake3 hides this message)')

    items = load_manifest(require_existing=True)

    save_manifest_needed = False;

    for item in items:
        try:
            _ = item.folder_name
        except AttributeError:
            item.folder_name = item.title

    games_to_check_base = sorted(items, key=lambda g: g.folder_name)

    if skipids:
        formattedSkipIds =  ', '.join(map(str, skipids))
        info('skipping files with ids in {%s}' % formattedSkipIds)
        skipped = resolve_ids_and_report(games_to_check_base, skipids, '-skipids')    # also reports what matches no game
        games_to_check = [game for game in games_to_check_base if game.id not in skipped]
    elif ids:
        selected = resolve_ids_and_report(games_to_check_base, ids, '-ids')
        games_to_check = [game for game in games_to_check_base if game.id in selected]
        if not games_to_check:
            formattedIds =  ', '.join(map(str, ids))
            warn('no known files with ids in {%s} where found' % formattedIds)
            return
    else:
        info('verifying all known files in the manifest')
        games_to_check =  games_to_check_base

    if skipfiles:
        formattedSkipFiles = "'" + "', '".join(skipfiles) + "'"
        info("skipping files that match: {%s}" % formattedSkipFiles)

    _handle_game_renames_and_save(gamedir, items, False)


    if clean_on_fail:
        # create orphan root dir
        orphan_root_dir = os.path.join(gamedir, ORPHAN_DIR_NAME)
        if not os.path.isdir(orphan_root_dir):
            os.makedirs(orphan_root_dir)



    for game in games_to_check:
        game_changed = False
        try:
            _ = game.galaxyDownloads
        except AttributeError:
            game.galaxyDownloads = []
            game_changed = True;

        try:
            a = game.sharedDownloads
        except AttributeError:
            game.sharedDownloads = []
            game_changed = True;


        if skipextras:
            verify_extras = []
        else:
            verify_extras = game.extras

        if skipstandalone:
            verify_downloads = []
        else:
            verify_downloads = game.downloads

        if skipgalaxy:
           verify_galaxyDownloads = []
        else:
            verify_galaxyDownloads = game.galaxyDownloads

        if skipshared:
            verify_sharedDownloads = []
        else:
            verify_sharedDownloads = game.sharedDownloads


        downloadsOS = [game_item for game_item in verify_downloads if os_selected(game_item, os_list)]
        verify_downloads = downloadsOS

        downloadsOS = [game_item for game_item in verify_galaxyDownloads if os_selected(game_item, os_list)]
        verify_galaxyDownloads = downloadsOS

        downloadsOS = [game_item for game_item in verify_sharedDownloads if os_selected(game_item, os_list)]
        verify_sharedDownloads = downloadsOS


        valid_langs = []
        for lang in lang_list:
            valid_langs.append(LANG_TABLE[lang])

        fallback_name = LANG_TABLE[lang_fallback] if lang_fallback else None
        verify_downloads = filter_languages(verify_downloads, valid_langs, fallback_name)
        verify_galaxyDownloads = filter_languages(verify_galaxyDownloads, valid_langs, fallback_name)
        verify_sharedDownloads = filter_languages(verify_sharedDownloads, valid_langs, fallback_name)

        zipSplitArchiveFailCache = []

        game_missing = []      # Refactoring: the files of this game that are missing, reported together after the loop below
        game_files = len(verify_downloads + verify_galaxyDownloads + verify_sharedDownloads + verify_extras)
        for itm in verify_downloads + verify_galaxyDownloads + verify_sharedDownloads +verify_extras:
            try:
                _ = itm.prev_verified
            except AttributeError:
                itm.prev_verified = False
                game_changed = True;

            try:
                _ = itm.unreleased
            except AttributeError:
                itm.unreleased = False

            if itm.unreleased:
                continue

            if itm.name is None:
                warn('no known filename for "%s (%s)"' % (game.title, itm.desc))
                continue

            item_count += 1

            skipfile_skip = check_skip_file(itm.name, skipfiles)
            if skipfile_skip:
                info('skipping %s (matches %s)' % (itm.name, skipfile_skip))
                skip_cnt += 1
                continue

            unsafe = unsafe_file_name_reason(itm.name)
            if unsafe:
                _report_refused_name(game.folder_name, itm.name, unsafe)
                continue

            itm_dirpath = os.path.join(game.folder_name, itm.name)
            itm_file = os.path.join(gamedir, game.folder_name, itm.name)



            if os.path.isfile(itm_file):
                info('verifying %s...' % itm_dirpath)


                if itm.prev_verified and not force_verify:
                    info('skipping previously verified %s' % itm_dirpath)
                    prev_verified_cnt += 1
                    continue


                fail = False
                if check_filesize and itm.size is not None:
                    if itm.size != os.path.getsize(itm_file):
                        warn('mismatched file size for %s' % itm_dirpath)
                        run_report.fail(itm_dirpath, 'wrong file size')
                        bad_size_cnt += 1
                        fail = True
                # Entry 38: BLAKE3 is not used for a file without md5 that is flagged as changed (the recorded one may be of the old content)
                item_b3 = b3_on and not (itm.md5 is None and getattr(itm, 'force_change', False))
                stored_b3 = (getattr(itm, 'blake3', None) or None) if item_b3 else None
                want_md5 = check_md5 and itm.md5 is not None
                md5_proven = False      # the content is known to equal what the manifest's md5 describes
                record_b3 = None        # a BLAKE3 to store in the manifest if the file passes everything
                if not fail and stored_b3:
                    current_b3 = hash_file(itm_file, md5=False, blake3=True)['blake3']
                    if current_b3 == stored_b3:
                        b3_match_cnt += 1
                        md5_proven = itm.md5 is not None    # a recorded BLAKE3 only exists for content that passed the md5 check
                    elif want_md5:
                        if itm.md5 == hashfile(itm_file):
                            warn('the recorded blake3 of %s was stale (the md5 matches); it is refreshed' % itm_dirpath)
                            record_b3 = current_b3
                            md5_proven = True
                        else:
                            warn('mismatched md5 for %s' % itm_dirpath)
                            run_report.fail(itm_dirpath, 'wrong checksum (md5)')
                            bad_md5_cnt += 1
                            fail = True
                    else:
                        warn('blake3 of %s differs from the one recorded when it last passed verification' % itm_dirpath)
                        run_report.fail(itm_dirpath, 'changed since last verification (blake3)')
                        bad_b3_cnt += 1
                        fail = True
                elif not fail:
                    # Both hashes in one read pass. A BLAKE3 baseline is only recorded for a file whose content was actually
                    # confirmed: by its md5, or - for types without md5 - by a known size (the zip test follows below).
                    hash_md5 = want_md5
                    hash_b3 = item_b3 and (want_md5 or (itm.md5 is None and check_filesize and itm.size is not None))
                    if hash_md5 or hash_b3:
                        hashes = hash_file(itm_file, md5=hash_md5, blake3=hash_b3)  #MD5 is not reliable if size doesn't match
                        if hash_md5:
                            if itm.md5 != hashes['md5']:
                                warn('mismatched md5 for %s' % itm_dirpath)
                                run_report.fail(itm_dirpath, 'wrong checksum (md5)')
                                bad_md5_cnt += 1
                                fail = True
                            else:
                                md5_proven = True
                        if hash_b3 and not fail:
                            record_b3 = hashes['blake3']
                if not fail and check_zips:
                     #Doesn't matter if it's a valid zip if size / MD5 are wrong, it's not the right zip
                    if (itm.name.lower().endswith('.zip.001')):
                            badZipException = zipfile.BadZipFile

                            multiZipNames = _multi_zip_parts(itm.name, itm_file)
                            multiZipNamesSort = []
                            for multiZipName in multiZipNames:
                                ext = os.path.splitext(multiZipName)[1].lstrip('.')
                                if ext.isdigit():
                                    multiZipNamesSort.append((int(ext), multiZipName))
                            multiZipNamesSort.sort(key=lambda x: x[0])
                            multiZipNames = [x for _,x in multiZipNamesSort]
                            multiZip = [os.path.join(gamedir, game.folder_name, x) for x in multiZipNames]
                            if (high_memory or free_tmp_space):
                                blocksize = 65536
                                try:
                                    with (io.BytesIO() if high_memory else tempfile.TemporaryFile()) as tmpfullzip:
                                        for zipName in multiZip:
                                            with open(zipName, "rb") as z:
                                                buf = z.read(blocksize)
                                                debug("Reading: " + zipName)
                                                while len(buf) > 0:
                                                    tmpfullzip.write(buf)
                                                    buf = z.read(blocksize)

                                        zipfile.ZipFile(tmpfullzip).testzip()
                                except (badZipException,zlib.error) as e:
                                    zipSplitArchiveFailCache = zipSplitArchiveFailCache + multiZipNames
                                    warn('zip test failed for %s' % itm_dirpath)
                                    run_report.fail(itm_dirpath, 'zip test failed')
                                    fail = True
                                    bad_zip_cnt += 1
                                except MemoryError:
                                    warn('Not enough memory to test zip archive set, falling back to name/size check for %s' % itm_dirpath)
                                except IOError as e:
                                    if e.errno == errno.ENOSPC:
                                        warn('Not enough disk space to test zip archive set, falling back to name/size check for %s' % itm_dirpath)
                                    elif e.errno == errno.EDQUOT:
                                        warn('Not enough disk quota to test zip archive set, falling back to name/size check for %s' % itm_dirpath)
                                    else:
                                        raise
                                except NotImplementedError: #Temp work around until implement support
                                    warn('Unsupported file compression method, falling back to name/size check for %s' % itm_dirpath)
                    elif itm.name in zipSplitArchiveFailCache:
                        warn('zip test failed for %s' % itm_dirpath)
                        run_report.fail(itm_dirpath, 'zip test failed')
                        fail = True
                        bad_zip_cnt += 1
                    elif itm.name.lower().endswith('.zip'):
                        try:
                            if not test_zipfile(itm_file):
                                warn('zip test failed for %s' % itm_dirpath)
                                run_report.fail(itm_dirpath, 'zip test failed')
                                bad_zip_cnt += 1
                                fail = True
                        except NotImplementedError: #Temp work around until implement support
                            warn('Unsupported file compression method, falling back to name/size check for %s' % itm_dirpath)
                if delete_on_fail and fail:
                    info('deleting %s' % itm_dirpath)
                    os.remove(itm_file)
                    del_file_cnt += 1
                if clean_on_fail and fail:
                    info('cleaning %s' % itm_dirpath)
                    clean_file_cnt += 1
                    dest_dir = os.path.join(orphan_root_dir, game.title)
                    if not os.path.isdir(dest_dir):
                        os.makedirs(dest_dir)
                    move_with_increment_on_clash(itm_file, os.path.join(dest_dir,itm.name))
                old_verify = itm.prev_verified
                try:
                    old_force_change = itm.force_change
                except AttributeError:
                    itm.force_change = False
                    old_force_change = False
                try:
                    old_last_updated = itm.old_updated
                except AttributeError:
                    itm.old_updated = None
                    old_last_updated = None
                if not fail:
                    itm.prev_verified= True;
                    if md5_proven:
                        itm.force_change = False #Verified as correct by MD5 match (or by the BLAKE3 recorded for an MD5-verified file)
                        itm.old_updated = itm.updated
                    if record_b3 and getattr(itm, 'blake3', None) != record_b3:
                        itm.blake3 = record_b3
                        b3_recorded_cnt += 1
                        game_changed = True
                    if permissive_change_clear:
                        itm.force_change = False #Flag has been set to accept matching name / size and passing the zip test as the correct file
                        itm.old_updated = itm.updated
                else:
                    itm.prev_verified=False;
                if (old_verify != itm.prev_verified or old_last_updated != itm.old_updated or itm.force_change != old_force_change):
                    game_changed = True;
            else:
                if itm.prev_verified:
                    itm.prev_verified=False;
                    game_changed = True
                game_missing.append(itm_dirpath)
                run_report.fail(itm_dirpath, 'missing')
                missing_cnt += 1
        if game_missing:
            # Refactoring: a game that has not been downloaded (yet) printed one warning per file, 99 lines for 14 games. Up to
            # MISSING_FILES_LISTED files are still named; beyond that one line per game says how many, and the names go to debug.
            if len(game_missing) <= MISSING_FILES_LISTED:
                for missing_path in game_missing:
                    warn('missing file %s' % missing_path)
            else:
                warn('%s: %d of %d files missing' % (game.folder_name, len(game_missing), game_files))
                for missing_path in game_missing:
                    debug('missing file %s' % missing_path)
        if (game_changed):
            item_idx = item_checkdb(game.id, items)
            if item_idx is not None:
                items[item_idx] = game
                save_manifest(items)
            else:
                warn("We are verifying an item that's not in the DB ???")

    info('')
    info('--totals------------')
    info('known items......... %d' % item_count)
    if not force_verify:
        info('pre-verified items.. %d' % prev_verified_cnt)
    run_report.count('files in the manifest', item_count)
    run_report.count('files present', item_count - missing_cnt - del_file_cnt - clean_file_cnt)
    info('have items.......... %d' % (item_count - missing_cnt - del_file_cnt - clean_file_cnt))
    info('skipped items....... %d' % skip_cnt)
    info('missing items....... %d' % (missing_cnt + del_file_cnt + clean_file_cnt))
    if check_md5:
        info('md5 mismatches...... %d' % bad_md5_cnt)
    if b3_on:
        info('blake3 matches...... %d' % b3_match_cnt)
        info('blake3 recorded..... %d' % b3_recorded_cnt)
        info('blake3 mismatches... %d' % bad_b3_cnt)
    if check_filesize:
        info('size mismatches..... %d' % bad_size_cnt)
    if check_zips:
        info('zipfile failures.... %d' % bad_zip_cnt)
    if delete_on_fail:
        info('deleted items....... %d' % del_file_cnt)
    if clean_on_fail:
        info('cleaned items....... %d' % clean_file_cnt)

def rmtree_force(path):
    """shutil.rmtree that also removes read-only files and folders. Windows refuses to delete a file with the read-only attribute (Git
    sets it on its objects, so a .git folder in !orphaned could not be deleted), and a folder without write permission on POSIX
    cannot lose its files. A failure that is not a permission problem is raised as usual."""
    def make_writable_and_retry(func, failed_path, error_info):
        exc = error_info[1] if isinstance(error_info, tuple) else error_info       # onerror gives exc_info, onexc gives the exception
        if not isinstance(exc, PermissionError):
            raise exc
        targets = [failed_path]
        if os.path.abspath(failed_path) != os.path.abspath(path):
            targets.append(os.path.dirname(failed_path))
        for target in targets:
            try:
                os.chmod(target, stat.S_IRWXU)
            except OSError:
                pass
        func(failed_path)
    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=make_writable_and_retry)                         # onerror is deprecated from 3.12
    else:
        shutil.rmtree(path, onerror=make_writable_and_retry)


def tree_size(path):
    """(number of files, bytes) of a file or of everything below a folder. Links are counted as themselves and not followed."""
    if os.path.islink(path) or not os.path.isdir(path):
        try:
            return 1, (0 if os.path.islink(path) else os.path.getsize(path))
        except OSError:
            return 1, 0
    files, size = 0, 0
    for root, dirs, names in os.walk(path):
        for name in names:
            full = os.path.join(root, name)
            files += 1
            try:
                size += 0 if os.path.islink(full) else os.path.getsize(full)
            except OSError:
                pass
    return files, size


TRASH_ALL_LISTED_ENTRIES = 20
TRASH_LIST_PER_FOLDER = 20          # entries listed per folder that is about to be deleted (not in a dry run)
TRASH_LIST_TOTAL = 200              # lines of folder contents listed in one run (not in a dry run)
LISTING_INDENT = '      '


def folder_contents_lines(path, full, budget):
    """What is inside the folder at path, as indented lines to show before the folder is deleted.
    full=True (a dry run): every file below the folder with its path inside the folder and its size, empty folders as '(empty)'; no limit.
    full=False: the direct contents only, a file with its size and a subfolder as 'name\\ (N files, size)', at most TRASH_LIST_PER_FOLDER
    entries per folder and, over all the folders that share `budget` (a list with the lines left), TRASH_LIST_TOTAL lines; what is left out
    is counted. Links are shown as links and never followed."""
    def size_of(full_path):
        try:
            return pretty_size(os.path.getsize(full_path))
        except OSError:
            return '?'
    def describe(full_path, shown_name):
        if os.path.islink(full_path):
            return '%s (link)' % shown_name
        if os.path.isdir(full_path):
            files, size = tree_size(full_path)
            return '%s%s (%d file%s, %s)' % (shown_name, os.sep, files, '' if files == 1 else 's', pretty_size(size))
        return '%s   %s' % (shown_name, size_of(full_path))
    try:
        entries = sorted(os.listdir(path))
    except OSError:
        return [LISTING_INDENT + '(contents cannot be listed)']
    if not entries:
        return [LISTING_INDENT + '(empty)']
    lines = []
    if full:
        for root, dirs, files in os.walk(path):
            dirs.sort()
            relative = os.path.relpath(root, path)
            prefix = '' if relative == '.' else relative + os.sep
            for name in list(dirs):
                if os.path.islink(os.path.join(root, name)):         # os.walk lists a link to a folder with the folders; do not go into it
                    lines.append('%s%s (link)' % (prefix, name))
                    dirs.remove(name)
            if not dirs and not files and relative != '.':
                lines.append('%s%s (empty)' % (relative, os.sep))
            for name in sorted(files):
                lines.append(describe(os.path.join(root, name), prefix + name))
        return [LISTING_INDENT + line for line in lines]
    shown = 0
    for name in entries:
        if shown >= TRASH_LIST_PER_FOLDER or budget[0] <= 0:
            break
        lines.append(LISTING_INDENT + describe(os.path.join(path, name), name))
        shown += 1
        budget[0] -= 1
    left = len(entries) - shown
    if left > 0:
        if shown < TRASH_LIST_PER_FOLDER:        # stopped by the limit for the whole run, not by the one for this folder
            lines.append(LISTING_INDENT + '(%d item%s not listed: the limit of %d lines was reached; -dryrun lists everything)'
                         % (left, '' if left == 1 else 's', TRASH_LIST_TOTAL))
        else:
            lines.append(LISTING_INDENT + '... and %d more item%s (-dryrun lists everything)' % (left, '' if left == 1 else 's'))
    return lines


def cmd_trash(cleandir,installers,images,folders,relaxed,dryrun):
    """Deletes from !orphaned: files that are exact duplicates of the file of the same name in the game folder of the same name,
    plus what -installers, -images, -folders and -relaxed add. Says at the end what it looked at and why things were kept."""
    orphaned_root_dir = os.path.join(cleandir, ORPHAN_DIR_NAME)
    if not os.path.isdir(orphaned_root_dir):
        info("there is no '%s' folder in '%s': nothing to trash" % (ORPHAN_DIR_NAME, cleandir))
        return
    names = sorted(os.listdir(orphaned_root_dir))
    loose_files = [name for name in names if not os.path.isdir(os.path.join(orphaned_root_dir, name))]
    looked_at, duplicates, subfolders = 0, 0, 0
    kept_no_partner, kept_differs, kept_folders = 0, 0, []
    listing_budget = [TRASH_LIST_TOTAL]
    for dir in names:
        testdir= os.path.join(orphaned_root_dir,dir)
        if os.path.isdir(testdir):
            looked_at += 1
            reference_dir = os.path.join(cleandir,dir)
            refresh_contents = False
            if folders:
                if relaxed or os.path.isdir(reference_dir):
                    try:
                        listing = folder_contents_lines(testdir, dryrun, listing_budget)       # before the folder is gone
                        if (not dryrun):
                            rmtree_force(testdir)
                            run_report.count('folders deleted')
                        info("Deleting " + testdir)
                        for line in listing:
                            info(line)
                    except Exception as e:
                        error("Failed to delete directory: " + testdir)
                        run_report.fail(testdir, 'could not be deleted: ' + str(e))
            if os.path.isdir(testdir):
                contents = os.listdir(testdir)
                if images:
                    images_folder = os.path.join(testdir,IMAGES_DIR_NAME)
                    if os.path.isdir(images_folder):
                        if relaxed or os.path.isdir(os.path.join(reference_dir,IMAGES_DIR_NAME)):
                            listing = folder_contents_lines(images_folder, dryrun, listing_budget)
                            if (not dryrun):
                                rmtree_force(images_folder)
                                run_report.count('image folders deleted')
                                refresh_contents=True
                            info("Deleting " + images_folder )
                            for line in listing:
                                info(line)
                if (refresh_contents):
                    contents = os.listdir(testdir)
                    refresh_contents = False
                if installers:
                    deletecontents = [x for x in contents if (len(x.rsplit(os.extsep,1)) > 1 and (os.extsep + x.rsplit(os.extsep,1)[1]) in INSTALLERS_EXT)]
                    for content in deletecontents:
                        contentpath = os.path.join(testdir,content)
                        if (not dryrun):
                            os.remove(contentpath)
                            run_report.count('files deleted', 1)
                            refresh_contents=True
                        info("Deleting " + contentpath )
                if (refresh_contents):
                    contents = os.listdir(testdir)
                    refresh_contents = False
                if not os.path.isdir(reference_dir):
                    info("Reference directory does not exist so {} can't have duplicates. ".format(testdir))
                    kept_folders.append(dir)
                else:
                    for content in contents:
                        content_path = os.path.join(testdir,content)
                        reference_content_path = os.path.join(reference_dir,content)
                        if os.path.isdir(content_path):
                            subfolders += 1                      # only files directly in the folder are compared
                        elif os.path.isfile(reference_content_path):
                            if relaxed or ( os.path.getsize(content_path) == os.path.getsize(reference_content_path) and hashfile(content_path) == hashfile(reference_content_path)):
                                if (not dryrun):
                                    os.remove(content_path)
                                    run_report.count('files deleted', 1)
                                    refresh_contents=True
                                duplicates += 1
                                info("Deleting " + content_path )
                            else:
                                kept_differs += 1
                        else:
                            kept_no_partner += 1
                if (refresh_contents):
                    contents = os.listdir(testdir)
                    refresh_contents = False
                if (len(contents) == 0):
                    try:
                        if (not dryrun):
                            os.rmdir(testdir)
                        info("Removed empty directory " + testdir)
                    except OSError:
                        pass
    # What was looked at, so a run that deleted nothing says why
    if not names:
        info("'%s' is empty: nothing to trash" % ORPHAN_DIR_NAME)
        return
    verb = 'would be deleted' if dryrun else 'deleted'
    info("trash: looked at %d folder%s in '%s'; %d duplicate file%s %s" % (looked_at, '' if looked_at == 1 else 's', ORPHAN_DIR_NAME,
                                                                      duplicates, '' if duplicates == 1 else 's', verb))
    something_left = False
    if kept_no_partner:
        info("   kept %d file%s: the game folder of the same name has no file of that name" % (kept_no_partner, '' if kept_no_partner == 1 else 's'))
        something_left = True
    if kept_differs:
        info("   kept %d file%s: size or content differs from the game file of the same name" % (kept_differs, '' if kept_differs == 1 else 's'))
        something_left = True
    if kept_folders:
        info("   kept %d folder%s without a game folder of that name (not looked into): %s%s" % (
            len(kept_folders), '' if len(kept_folders) == 1 else 's', ', '.join(kept_folders[:5]), ', ...' if len(kept_folders) > 5 else ''))
        something_left = True
    if subfolders:
        info("   not looked at: %d subfolder%s inside these folders (only files directly in a folder are compared)" % (subfolders, '' if subfolders == 1 else 's'))
        something_left = True
    if loose_files:
        info("   not looked at: %d loose file%s directly in '%s' (only folders are looked at)" % (len(loose_files), '' if len(loose_files) == 1 else 's', ORPHAN_DIR_NAME))
        something_left = True
    if something_left:
        info("   to delete everything in '%s' for good, use: clean -trash -all" % ORPHAN_DIR_NAME)


def cmd_trash_all(cleandir, dryrun, assume_yes):
    """Deletes EVERYTHING in !orphaned (loose files, folders, subfolders); the folder !orphaned itself stays. Shows what will go and
    asks first when a person is there to ask; without a terminal it refuses unless assume_yes (-yes) says the deletion is meant."""
    orphaned_root_dir = os.path.join(cleandir, ORPHAN_DIR_NAME)
    if not os.path.isdir(orphaned_root_dir):
        info("there is no '%s' folder in '%s': nothing to trash" % (ORPHAN_DIR_NAME, cleandir))
        return
    names = sorted(os.listdir(orphaned_root_dir))
    if not names:
        info("'%s' is empty: nothing to trash" % ORPHAN_DIR_NAME)
        return
    entries, total_files, total_size = [], 0, 0
    for name in names:
        files, size = tree_size(os.path.join(orphaned_root_dir, name))
        entries.append((name, files, size))
        total_files += files
        total_size += size
    info("'%s' holds %d item%s: %d file%s, %s" % (ORPHAN_DIR_NAME, len(entries), '' if len(entries) == 1 else 's',
                                               total_files, '' if total_files == 1 else 's', pretty_size(total_size)))
    listing_budget = [TRASH_LIST_TOTAL]
    listed = entries if dryrun else entries[:TRASH_ALL_LISTED_ENTRIES]          # a dry run is the place to look at everything
    for name, files, size in listed:
        entry_path = os.path.join(orphaned_root_dir, name)
        is_folder = os.path.isdir(entry_path) and not os.path.islink(entry_path)
        info("   %s%s   %d file%s, %s" % (name, os.sep if is_folder else '', files, '' if files == 1 else 's', pretty_size(size)))
        if is_folder:
            for line in folder_contents_lines(entry_path, dryrun, listing_budget):
                info(line)
    if len(listed) < len(entries):
        info("   ... and %d more item%s (-dryrun lists everything)" % (len(entries) - len(listed), '' if len(entries) - len(listed) == 1 else 's'))
    if dryrun:
        info("dry run: nothing was deleted")
        return
    if not assume_yes:
        if sys.stdin is None or not sys.stdin.isatty():
            error("-all deletes everything in '%s' for good and asks first, but there is no terminal to ask on. Nothing was deleted. "
                  "Run it from a terminal, or add -yes if the deletion is meant to run unattended." % ORPHAN_DIR_NAME)
            run_report.fail(orphaned_root_dir, 'not deleted: no terminal to ask for confirmation (add -yes for unattended runs)')
            return
        if not ask_yes_no("Delete all %d item%s (%s) from '%s' for good?" % (len(entries), '' if len(entries) == 1 else 's',
                                                                           pretty_size(total_size), ORPHAN_DIR_NAME)):
            info("cancelled: nothing was deleted")
            return
        info("confirmed: deleting everything in '%s'" % ORPHAN_DIR_NAME)
    else:
        info("-yes given: deleting everything in '%s' without asking" % ORPHAN_DIR_NAME)
    for name, files, size in entries:
        path = os.path.join(orphaned_root_dir, name)
        try:
            if os.path.islink(path):
                try:
                    os.unlink(path)
                except OSError:
                    os.rmdir(path)                        # a link to a folder on Windows
                run_report.count('orphaned links deleted')
            elif os.path.isdir(path):
                rmtree_force(path)
                run_report.count('orphaned folders deleted', 1, size)
            else:
                try:
                    os.remove(path)
                except PermissionError:
                    os.chmod(path, stat.S_IRWXU)          # a read-only file
                    os.remove(path)
                run_report.count('orphaned files deleted', 1, size)
            info("Deleting " + path)
        except Exception as e:
            error("Failed to delete: " + path)
            run_report.fail(path, 'could not be deleted: ' + str(e))


def cmd_clear_partial_downloads(cleandir,dryrun):
    """Deletes the unfinished downloads: the game folders in !downloading, except !provisional (see cmd_clear_provisional).
    Says what it found, so a run that deleted nothing says why."""
    downloading_root_dir = os.path.join(cleandir, DOWNLOADING_DIR_NAME)
    if not os.path.isdir(downloading_root_dir):
        info("there is no '%s' folder in '%s': no partial downloads to delete" % (DOWNLOADING_DIR_NAME, cleandir))
        return
    names = [name for name in sorted(os.listdir(downloading_root_dir)) if name != PROVISIONAL_DIR_NAME]
    folders = [name for name in names if os.path.isdir(os.path.join(downloading_root_dir, name))]
    loose_files = [name for name in names if name not in folders]
    deleted = 0
    for dir in folders:
        testdir= os.path.join(downloading_root_dir,dir)
        try:
            if (not dryrun):
                rmtree_force(testdir)
                run_report.count('partial download folders deleted')
            deleted += 1
            info("Deleting " + testdir)
        except Exception as e:
            error("Failed to delete directory: " + testdir)
            run_report.fail(testdir, 'could not be deleted: ' + str(e))
    if folders:
        info("partials: %d unfinished download folder%s %s" % (deleted, '' if deleted == 1 else 's', 'would be deleted' if dryrun else 'deleted'))
    else:
        info("partials: no unfinished downloads. '%s' has no game folders (an unfinished download is a folder %s with the file in it)"
             % (DOWNLOADING_DIR_NAME, os.path.join(DOWNLOADING_DIR_NAME, '<game>')))
    if loose_files:
        info("   not touched: %d loose file%s directly in '%s' (only game folders count as unfinished downloads)"
             % (len(loose_files), '' if len(loose_files) == 1 else 's', DOWNLOADING_DIR_NAME))


def cmd_clear_provisional(cleandir,dryrun):
    """Deletes what is in !downloading/!provisional: finished files that the next download would move into place. Folders (one per
    game) and loose files are both removed; the !provisional folder itself stays."""
    provisional_root_dir = os.path.join(cleandir, DOWNLOADING_DIR_NAME, PROVISIONAL_DIR_NAME)
    if not os.path.isdir(provisional_root_dir):
        info("there is no '%s' folder in '%s': no finished files are waiting there" % (os.path.join(DOWNLOADING_DIR_NAME, PROVISIONAL_DIR_NAME), cleandir))
        return
    names = sorted(os.listdir(provisional_root_dir))
    deleted = 0
    for name in names:
        path = os.path.join(provisional_root_dir, name)
        try:
            if os.path.isdir(path) and not os.path.islink(path):
                if (not dryrun):
                    rmtree_force(path)
                    run_report.count('provisional folders deleted')
            else:
                size = os.path.getsize(path) if os.path.isfile(path) else 0
                if (not dryrun):
                    os.remove(path)
                    run_report.count('provisional files deleted', 1, size)
            deleted += 1
            info("Deleting " + path)
        except Exception as e:
            error("Failed to delete: " + path)
            run_report.fail(path, 'could not be deleted: ' + str(e))
    if names:
        info("provisional: %d item%s %s" % (deleted, '' if deleted == 1 else 's', 'would be deleted' if dryrun else 'deleted'))
    else:
        info("provisional: nothing is waiting in '%s'" % os.path.join(DOWNLOADING_DIR_NAME, PROVISIONAL_DIR_NAME))


def ensure_attribute(obj, name, default):
    """Gives obj the attribute `name` with the value `default` if it does not have it yet (an item from the manifest of an older version);
    returns the value the attribute has."""
    if not hasattr(obj, name):
        setattr(obj, name, default)
    return getattr(obj, name)


def _orphan_game_file(cleandir, game_dir_name, filename, orphan_root_dir, dryrun, reason=''):
    """Moves one file of a game folder to the orphan folder; with dryrun only says so and works out the size. Returns the size of the file
    if it was moved (or would be), None if it could not be (that is reported as an error and in the summary of the run)."""
    shown = os.path.join(game_dir_name, filename)
    info("orphaning file '{}'{}".format(shown, reason))
    dest_dir = os.path.join(orphan_root_dir, game_dir_name)
    file_to_move = os.path.join(cleandir, game_dir_name, filename)
    try:
        file_size = os.path.getsize(file_to_move)
        if not dryrun:
            os.makedirs(dest_dir, exist_ok=True)
            move_with_increment_on_clash(file_to_move, os.path.join(dest_dir, filename))
            run_report.count('files moved to the orphan folder', 1, file_size)
        return file_size
    except Exception as e:
        if dryrun:
            warn("could not look at '{}': {}".format(shown, e))
        else:
            error(str(e))
            error("could not move to destination '{}'".format(os.path.join(dest_dir, filename)))
            run_report.fail(shown, 'could not be moved to the orphan folder: ' + str(e))
        return None


def cmd_clean(cleandir, dryrun, items=None):
    if items is None:
        items = load_manifest()
    items_by_title = {}
    total_size = 0  # in bytes
    have_cleaned = False
    move_failed = False


    # make convenient dict with title/dirname as key
    for item in items:
        items_by_title[ensure_attribute(item, 'folder_name', item.title)] = item

    # create orphan root dir
    orphan_root_dir = os.path.join(cleandir, ORPHAN_DIR_NAME)
    if not os.path.isdir(orphan_root_dir):
        if not dryrun:
            os.makedirs(orphan_root_dir)

    info("scanning local directories within '{}'...".format(cleandir))
    _handle_game_renames_and_save(cleandir, items, dryrun)
    for cur_dir in sorted(os.listdir(cleandir)):
        changed_game_items = {}
        cur_fulldir = os.path.join(cleandir, cur_dir)
        if os.path.isdir(cur_fulldir) and cur_dir not in ORPHAN_DIR_EXCLUDE_LIST:
            if cur_dir not in items_by_title:
                info("orphaning dir  '{}'".format(cur_dir))
                have_cleaned = True
                total_size += get_total_size(cur_fulldir)
                if not dryrun:
                    move_with_increment_on_clash(cur_fulldir, os.path.join(orphan_root_dir,cur_dir))
                    run_report.count('folders moved to the orphan folder')
            else:
                # dir is valid game folder, check its files
                game_items = (items_by_title[cur_dir].downloads + items_by_title[cur_dir].galaxyDownloads +
                              items_by_title[cur_dir].sharedDownloads + items_by_title[cur_dir].extras)
                has_unknown_filename = any(game_item.name is None and not getattr(game_item, 'unreleased', False) for game_item in game_items)
                expected_filenames = [game_item.name for game_item in game_items if game_item.name is not None]
                if has_unknown_filename:
                    warn("Not orphaning unrecognized files from %s because one or more manifest filenames are unknown" % cur_fulldir)
                for game_item in game_items:
                    ensure_attribute(game_item, 'updated', None)
                    ensure_attribute(game_item, 'old_updated', None)
                    expected_filenames.append(game_item.name)

                    if ensure_attribute(game_item, 'force_change', False) == True:
                        changed_game_items[game_item.name] = game_item
                for cur_dir_file in os.listdir(cur_fulldir):
                    if os.path.isdir(os.path.join(cleandir, cur_dir, cur_dir_file)):
                        continue  # leave subdirs alone
                    if not has_unknown_filename and cur_dir_file not in expected_filenames and cur_dir_file not in ORPHAN_FILE_EXCLUDE_LIST:
                        reason = ''                                         # a file the manifest does not know
                    elif cur_dir_file in changed_game_items and cur_dir_file in expected_filenames:
                        reason = ' as it has been marked for change.'      # a known file whose content is to be fetched again
                    else:
                        continue
                    moved_size = _orphan_game_file(cleandir, cur_dir, cur_dir_file, orphan_root_dir, dryrun, reason)
                    if moved_size is None:
                        move_failed = True
                    else:
                        have_cleaned = True
                        total_size += moved_size

    if have_cleaned:
        info('')
        info('total size of newly orphaned files: {}'.format(pretty_size(total_size)))
        if not dryrun:
            info('orphaned items moved to: {}'.format(orphan_root_dir))
            save_manifest(items)
    elif move_failed:
        warn('nothing could be moved to the orphan folder: see the errors above.')
    else:
        info('nothing to clean. nice and tidy!')

def clean_option_problem(args):
    """None if the options of `clean` fit together, else the message to show. -trash deletes for good, so it is never mixed with
    the stage that makes new orphans (a dry run could not show what a real run would delete), and its refinements (-installers,
    -images, -folders, -relaxed) do nothing without it."""
    if args.trash and args.orphans:
        return ("-orphans and -trash cannot be used in the same run: first move the files to '%s' (clean), look at them, then run "
                "clean -trash" % ORPHAN_DIR_NAME)
    refinements = [name for name in ('installers', 'images', 'folders', 'relaxed') if getattr(args, name, False)]
    if refinements and not args.trash:
        return '%s can only be used together with -trash' % ', '.join('-' + name for name in refinements)
    if getattr(args, 'all', False):
        if not args.trash:
            return '-all can only be used together with -trash'
        if refinements:
            return ('-all deletes everything in \'%s\', so %s would add nothing and cannot be combined with it' %
                    (ORPHAN_DIR_NAME, ', '.join('-' + name for name in refinements)))
    if getattr(args, 'yes', False) and not getattr(args, 'all', False):
        return '-yes can only be used together with -trash -all'
    return None


def clean_manifest_problem(cleandir, items):
    """None if the manifest lists games; otherwise the message saying why clean must not run. Without games every folder of the
    library is 'not in the manifest', so clean would move all of them to !orphaned. This happens when the manifest is read from the
    wrong place: it is looked for in the current working directory, and a missing manifest (no backup either) reads as an empty one."""
    if items:
        return None
    manifest = os.path.abspath(MANIFEST_FILENAME)
    if os.path.exists(manifest):
        state = "lists no games"
    else:
        state = "does not exist"
    return ("clean needs the manifest of your library, but '%s' %s (the manifest is read from the current folder, '%s'). Without it every "
            "folder in '%s' would count as an unknown game and be moved to '%s'. Nothing was changed. Run clean from the folder that "
            "holds %s, or run update first to make the manifest"
            % (manifest, state, os.getcwd(), os.path.abspath(cleandir), ORPHAN_DIR_NAME, MANIFEST_FILENAME))


def clean_target_problem(cleandir, items):
    """None if cleandir looks like the library folder that contains the game folders; otherwise the message saying why clean must not
    run on it. The mistake it catches: giving clean the folder of ONE game. Then the subfolders of that game (extras, ...) count as
    game folders, none is in the manifest, and they would all be moved to !orphaned, while the files of the game, which are what the
    person wanted looked at, are never checked.
    A folder is taken for a library as soon as one of its subfolders is a game folder of the manifest. Otherwise it is taken for the folder of
    one game if its own name is the folder name of a game of the manifest, or if it contains a file of the manifest (an installer or extra)
    of one game."""
    if not os.path.isdir(cleandir):
        return "'%s' is not a folder" % cleandir
    game_folders = {}
    for item in items:
        game_folders.setdefault(os.path.normcase(getattr(item, 'folder_name', None) or item.title), item)
    entries = sorted(os.listdir(cleandir))
    for name in entries:
        if name not in ORPHAN_DIR_EXCLUDE_LIST and os.path.isdir(os.path.join(cleandir, name)) and os.path.normcase(name) in game_folders:
            return None
    full = os.path.abspath(cleandir)
    own_name = os.path.normcase(os.path.basename(full))
    why, found = None, None
    if own_name in game_folders:
        found, why = game_folders[own_name], "its name is the folder name of that game"
    else:
        files = {os.path.normcase(name): name for name in entries if os.path.isfile(os.path.join(cleandir, name))}
        for key in sorted(game_folders):
            item = game_folders[key]
            for download in (getattr(item, 'downloads', []) + getattr(item, 'galaxyDownloads', []) + getattr(item, 'sharedDownloads', []) + getattr(item, 'extras', [])):
                if getattr(download, 'name', None) and os.path.normcase(download.name) in files:
                    found, why = item, "it contains the file '%s' of that game" % files[os.path.normcase(download.name)]
                    break
            if found is not None:
                break
    if found is None:
        return None
    return ("'%s' looks like the folder of one game ('%s': %s), not like the library folder that contains all the game folders. "
            "clean checks the folders inside the folder you give it, so here it would take the subfolders of this game for games of "
            "their own and move them to '%s'. Nothing was changed. Run it on the folder that contains this one instead: '%s'"
            % (full, getattr(found, 'folder_name', None) or found.title, why, ORPHAN_DIR_NAME, os.path.dirname(full)))


def cmd_clean_stages(gamedir, orphans, partials, provisional, trash, installers, images, folders, relaxed, dryrun, trash_all=False, yes=False):
    """`clean`: the stages that were asked for, in this order: unfinished downloads (-partials), finished files waiting in
    !provisional (-provisional), moving unknown files to !orphaned (-orphans), deleting from !orphaned (-trash). Without any stage
    only the move to !orphaned runs, as clean always did. Only that stage needs the manifest."""
    if not (partials or provisional or trash):
        orphans = True
    items = None
    if orphans:
        # Looked at before any stage runs, so a wrong folder is refused before anything is touched, also by -partials or -provisional
        # in the same run. Only this stage has a manifest to look at: the others work on !downloading and !orphaned alone.
        items = load_manifest()
        problem = clean_manifest_problem(gamedir, items)
        if problem:
            error(problem)
            run_report.fail(gamedir, 'clean stopped: there is no manifest that lists games')
            return
        problem = clean_target_problem(gamedir, items)
        if problem:
            error(problem)
            run_report.fail(gamedir, 'clean stopped: this does not look like the library folder')
            return
    if partials:
        info("clean: unfinished downloads")
        cmd_clear_partial_downloads(gamedir, dryrun)
    if provisional:
        info("clean: finished files waiting in '%s'" % os.path.join(DOWNLOADING_DIR_NAME, PROVISIONAL_DIR_NAME))
        cmd_clear_provisional(gamedir, dryrun)
    if orphans:
        if partials or provisional:
            info("clean: files and folders that are not in the manifest")
        cmd_clean(gamedir, dryrun, items)
    if trash:
        info("clean: deleting from '%s' for good" % ORPHAN_DIR_NAME)
        if trash_all:
            cmd_trash_all(gamedir, dryrun, yes)
        else:
            cmd_trash(gamedir, installers, images, folders, relaxed, dryrun)


class SelfUpdateError(Exception):
    """The release check could not be completed; the message says why, in words for the user."""


def parse_release_version(tag):
    """(major, minor, patch) of a release tag like 'v0.5.53' or '0.5.53', or None if it is not of that form. Anything else GitHub
    might send (a name with text, 'latest', an empty value) is rejected rather than guessed at."""
    match = re.match(r'^v?(\d{1,4})\.(\d{1,4})\.(\d{1,6})$', tag.strip()) if isinstance(tag, str) else None
    return tuple(int(part) for part in match.groups()) if match else None


def printable_text(text, limit=80):
    """Text that came from the internet, made safe to show on the console: control characters (escape sequences, line breaks) become
    spaces, runs of spaces become one, and a long text is cut."""
    text = ''.join(ch if ch.isprintable() else ' ' for ch in str(text))
    text = ' '.join(text.split())
    return text if len(text) <= limit else text[:limit - 3] + '...'


def fetch_latest_release():
    """Asks GitHub for the newest published release and returns {'version': (major, minor, patch), 'tag': text, 'title': text, 'url': text}.
    Raises SelfUpdateError if that is not possible or the answer is not what was expected. A plain request to the public GitHub API:
    no login data of any kind is sent (the GOG token is never involved), nothing is written to disk, redirects are not followed and the
    answer is read only up to SELFUPDATE_MAX_BYTES."""
    session = makeGitHubSession()
    try:
        response = session.get(REPO_HOME_URL + NEW_RELEASE_URL, timeout=HTTP_TIMEOUT, allow_redirects=False, stream=True)
    except requests.RequestException as e:
        raise SelfUpdateError('could not reach GitHub (%s)' % type(e).__name__)
    try:
        status = response.status_code
        if status in (301, 302, 303, 307, 308):
            raise SelfUpdateError('GitHub redirected the request (the repository may have moved); look at %s yourself' % RELEASES_PAGE_URL)
        if status == 404:
            raise SelfUpdateError('GitHub knows no published release of the repository')
        if status in (403, 429):
            raise SelfUpdateError('GitHub refused the request (HTTP %d, probably its limit for requests without a login); try again later' % status)
        if status != 200:
            raise SelfUpdateError('GitHub answered with HTTP %d' % status)
        body, size = [], 0
        try:
            for chunk in response.iter_content(chunk_size=16384):
                size += len(chunk)
                if size > SELFUPDATE_MAX_BYTES:
                    raise SelfUpdateError("GitHub's answer is unexpectedly large and was ignored")
                body.append(chunk)
        except requests.RequestException as e:
            raise SelfUpdateError('the answer of GitHub was interrupted (%s)' % type(e).__name__)
    finally:
        response.close()
    try:
        release = json.loads(b''.join(body).decode('utf-8'))
    except ValueError:
        raise SelfUpdateError("the answer of GitHub could not be understood")
    if not isinstance(release, dict):
        raise SelfUpdateError("the answer of GitHub could not be understood")
    if release.get('draft') or release.get('prerelease'):
        raise SelfUpdateError('GitHub named a draft or pre-release as the latest release; ignored')
    version = parse_release_version(release.get('tag_name'))
    if version is None:
        raise SelfUpdateError('the latest release has a tag that is not a version number (%s)' % printable_text(release.get('tag_name')))
    url = release.get('html_url')
    if not (isinstance(url, str) and url.startswith(RELEASES_PAGE_URL + '/')):
        url = RELEASES_PAGE_URL      # never show an address from the answer unless it is on this repository's release pages
    return {'version': version, 'tag': printable_text(release['tag_name'], 40), 'title': printable_text(release.get('name') or '', 80), 'url': url}


def cmd_selfupdate(check=True):
    """Says whether a newer release exists. Downloads and installs nothing, on purpose: a program that holds a GOG login must not
    replace itself from the internet without a way to check what it gets (signed releases are a later step, see the changelog)."""
    current = parse_release_version(__version__)
    info('this is version %s' % __version__)
    try:
        latest = fetch_latest_release()
    except SelfUpdateError as e:
        error('could not check for a newer release: %s' % e)
        run_report.fail('release check', str(e))
        return
    shown = latest['tag'] + (' (%s)' % latest['title'] if latest['title'] and latest['title'] != latest['tag'] else '')
    if current is None or latest['version'] > current:
        info('a newer release is available: %s' % shown)
        info('get it from %s' % latest['url'])
        info('nothing was downloaded or installed. Before you run a downloaded file, check it against SHA256SUMS and its build attestation (README: "Verifying a download").')
        run_report.count('newer releases available')
    elif latest['version'] == current:
        info('this is the latest release (%s)' % shown)
    else:
        info('this version is newer than the latest release (%s): a development version?' % shown)

def main(args):
    """Run the command. Returns the exit status: 0, or 1 if something failed (see the summary at the end of the run)."""
    global MANIFEST_FORMAT, MANIFEST_USE_BACKUP
    MANIFEST_FORMAT = getattr(args, 'manifestformat', MANIFEST_FORMAT)
    MANIFEST_USE_BACKUP = bool(getattr(args, 'usebackup', False))
    run_report.reset(args.command)
    stime = datetime.datetime.now()
    if args.command == 'list':
        consoleHandler.setStream(sys.stderr)    # the list itself goes to stdout, so it can be piped or redirected; messages to stderr

    if args.command in ('download', 'verify', 'import', 'backup') and (args.tags or args.skiptags or args.notags):
        if getattr(args, 'id', None):
            args.ids = [args.id]
        if not apply_tag_options(args):      # nothing to do, or no tag data: stop here, never fall through to 'all games'
            etime = datetime.datetime.now()
            run_report.log()
            info('--')
            info('total time: %s' % (etime - stime))
            return run_report.exit_status()

    if args.command == 'login':
        login_ok = cmd_login(args.username, args.password, browser=args.browser)
        return 0 if login_ok else 1  # no need to see time stats
    elif args.command == 'update':
        apply_os_lang_defaults(args, keep_everything=True)
        if (not args.skipknown) and (not args.updateonly) and (not args.standard):
            if (args.ids):
                args.full = True
        if args.wait > 0.0:
            info('sleeping for %.2fhr...' % args.wait)
            time.sleep(args.wait * 60 * 60)
        if not args.installers:
            args.installers = "standalone"
        cmd_update(args.os, args.lang, args.skipknown, args.updateonly, not args.full, args.ids, args.skipids,args.skiphidden,args.installers,args.resumemode,args.strictverify,args.strictdupe,args.lenientdownloadsupdate,args.strictextrasupdate,args.md5xmls,args.nochangelogs,args.diagnostic,lang_fallback=args.lang_fallback,tags=args.tags,skiptags=args.skiptags,movies=args.movies,moviequality=args.moviequality,notags=args.notags)
    elif args.command == 'download':
        if (args.id):
            args.ids = [args.id]
        apply_os_lang_defaults(args)
        if args.skipgames:
            args.skipstandalone = True
            args.skipgalaxy = True
            args.skipshared = True
        if args.wait > 0.0:
            info('sleeping for %.2fhr...' % args.wait)
            time.sleep(args.wait * 60 * 60)
        if args.downloadlimit is not None:
            args.downloadlimit = args.downloadlimit*1024.0*1024.0 #Convert to Bytes
        cmd_download(args.savedir, args.skipextras, args.skipids, args.dryrun, args.ids,args.os,args.lang,args.skipgalaxy,args.skipstandalone,args.skipshared, args.skipfiles,args.covers,args.backgrounds,args.skippreallocation,not args.nocleanimages,args.downloadlimit,lang_fallback=args.lang_fallback,use_blake3=not args.noblake3)
    elif args.command == 'import':
        args.skipgames = False
        args.skipextras = False
        apply_os_lang_defaults(args)
        if args.skipgames:
            args.skipstandalone = True
            args.skipgalaxy = True
            args.skipshared = True
        cmd_import(args.src_dir, args.dest_dir,args.os,args.lang,args.skipextras,args.skipids,args.ids,args.skipgalaxy,args.skipstandalone,args.skipshared,False,lang_fallback=args.lang_fallback)
    elif args.command == 'verify':
        #Hardcode these as false since extras currently do not have MD5s as such skipgames would give nothing and skipextras would change nothing. The logic path and arguments are present in case this changes, though commented out in the case of arguments)
        if args.clean:
            warn("The -clean option is deprecated, as the default behaviour has been changed to clean files that fail the verification checks. -noclean now exists for leaving files in place. Please update your scripts accordingly. ")
        if (args.id):
            args.ids = [args.id]
        apply_os_lang_defaults(args)
        if args.skipgames:
            args.skipstandalone = True
            args.skipgalaxy = True
            args.skipshared = True
        check_md5 = not args.skipmd5
        check_filesize = not args.skipsize
        check_zips = not args.skipzip
        free_tmp_space = not args.lowtmpspace
        cmd_verify(args.gamedir, args.skipextras,args.skipids,check_md5, check_filesize, check_zips, args.delete,not args.noclean,args.ids,  args.os, args.lang,args.skipgalaxy,args.skipstandalone,args.skipshared, args.skipfiles, args.forceverify,args.permissivechangeclear,args.highmemory,free_tmp_space,lang_fallback=args.lang_fallback,use_blake3=not args.noblake3)
    elif args.command == 'backup':
        apply_os_lang_defaults(args)
        if args.skipgames:
            args.skipstandalone = True
            args.skipgalaxy = True
            args.skipshared = True
        cmd_backup(args.src_dir, args.dest_dir,args.skipextras,args.os,args.lang,args.ids,args.skipids,args.skipgalaxy,args.skipstandalone,args.skipshared,lang_fallback=args.lang_fallback)
    elif args.command == 'clear_partial_downloads':
        warn("the command clear_partial_downloads is deprecated and will be removed; use: clean -partials")
        cmd_clear_partial_downloads(args.gamedir,args.dryrun)
    elif args.command == 'clean':
        cmd_clean_stages(args.gamedir, args.orphans, args.partials, args.provisional, args.trash, args.installers, args.images, args.folders, args.relaxed, args.dryrun, args.all, args.yes)
    elif args.command == 'list':
        cmd_list(args.words, args.os, args.skipos, args.lang, args.skiplang, args.format, args.tags, args.skiptags, args.notags)
    elif args.command == 'export':
        cmd_export(args.output, args.savedir, args.delimiter)
    elif args.command == 'wishlist':
        cmd_wishlist(args.output, args.csv, args.prices, args.country, args.currency, args.delimiter)
    elif args.command == "trash":
        warn("the command trash is deprecated and will be removed; use: clean -trash (with -installers, -images, -folders, -relaxed as before)")
        if (args.installersonly):
            args.installers = True
        cmd_trash(args.gamedir,args.installers,args.images,args.folders,args.relaxed,args.dryrun)
    elif args.command == 'selfupdate':
        cmd_selfupdate(args.check)
    elif args.command == "diagnostics":
        cmd_output_diagnostic_data(args.verbose)

    etime = datetime.datetime.now()
    run_report.log()
    info('--')
    info('total time: %s' % (etime - stime))
    return run_report.exit_status()

class Wakelock:
    #Mac Sleep support based on caffeine : https://github.com/jpn--/caffeine by Jeffrey Newman

    def __init__(self):

        if (platform.system() == "Windows"):
            self.ES_CONTINUOUS        = 0x80000000
            self.ES_AWAYMODE_REQUIRED = 0x00000040
            self.ES_SYSTEM_REQUIRED   = 0x00000001
            self.ES_DISPLAY_REQUIRED  = 0x00000002
            #Windows is not particularly consistent on what is required for a wakelock for a script that often uses a USB device, so define WAKELOCK for easy changing. This works on Windows 10 as of the October 2017 update.
            self.ES_WAKELOCK = self.ES_CONTINUOUS | self.ES_SYSTEM_REQUIRED | self.ES_DISPLAY_REQUIRED

        if (platform.system() == "Darwin"):

            self.PM_NODISPLAYSLEEP = 'NoDisplaySleepAssertion'
            self.PM_NOIDLESLEEP = "NoIdleSleepAssertion"
            self.PM_WAKELOCK = self.PM_NOIDLESLEEP
            self._kIOPMAssertionLevelOn = 255

            self.libIOKit = ctypes.cdll.LoadLibrary('/System/Library/Frameworks/IOKit.framework/IOKit')
            self.libIOKit.IOPMAssertionCreateWithName.argtypes = [ ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32) ]
            self.libIOKit.IOPMAssertionRelease.argtypes = [ ctypes.c_uint32 ]
            self._PMassertion = None
            self._PMassertID = ctypes.c_uint32(0)
            self._PMerrcode = None
            self._IOPMAssertionRelease = self.libIOKit.IOPMAssertionRelease


    def _macos_modules_available(self):
        """False (with one warning per run) when PyObjC is missing: the sleep inhibitor is then skipped, the program itself runs."""
        if CoreFoundation is not None and objc is not None:
            return True
        if not getattr(self, '_warned_no_pyobjc', False):
            self._warned_no_pyobjc = True
            warn("PyObjC is not installed, so the computer is not kept awake during the run (python -m pip install pyobjc-framework-Cocoa)")
        return False

    def _CFSTR(self,py_string):
        return CoreFoundation.CFStringCreateWithCString(None, py_string.encode('utf-8'), CoreFoundation.kCFStringEncodingUTF8)

    def raw_ptr(self,pyobjc_string):
        return objc.pyobjc_id(pyobjc_string.nsstring())

    def _IOPMAssertionCreateWithName(self,assert_name, assert_level, assert_msg):
        assertID = ctypes.c_uint32(0)
        p_assert_name = self.raw_ptr(self._CFSTR(assert_name))
        p_assert_msg = self.raw_ptr(self._CFSTR(assert_msg))
        errcode = self.libIOKit.IOPMAssertionCreateWithName(p_assert_name,
            assert_level, p_assert_msg, ctypes.byref(assertID))
        return (errcode, assertID)


    def _get_inhibitor(self):
        #try:
        #    return GnomeSessionInhibitor()
        #except Exception as e:
        #    debug("Could not initialise the gnomesession inhibitor: %s" % e)

        #try:
        #    return DBusSessionInhibitor('org.gnome.PowerManager',"/org/gnome/PowerManager",'org.gnome.PowerManager')
        #except Exception as e:
        #    debug("Could not initialise the gnome power manager inhibitor: %s" % e)


        #try:
        #    return DBusSessionInhibitor('.org.freedesktop.PowerManagement','/org/freedesktop/PowerManagement/Inhibit','org.freedesktop.PowerManagement.Inhibit')
        #except Exception as e:
        #    debug("Could not initialise the freedesktop power management inhibitor: %s" % e)


        try:
            return DBusSystemInhibitor('org.freedesktop.login1','/org/freedesktop/login1','org.freedesktop.login1.Manager')
        except Exception as e:
            warn("Could not initialise the systemd session inhibitor: %s" % e)


        return None


    def take_wakelock(self):
        if platform.system() == "Windows":
            ctypes.windll.kernel32.SetThreadExecutionState(self.ES_WAKELOCK)
        if platform.system() == "Darwin":
            if not self._macos_modules_available():
                return
            a = self.PM_WAKELOCK
            if self._PMassertion is not None and a != self._PMassertion:
                self.release_wakelock()
            if self._PMassertID.value ==0:
                self._PMerrcode, self._PMassertID = self._IOPMAssertionCreateWithName(a,self._kIOPMAssertionLevelOn,"gogrepoc")
                self._PMassertion = a
        if (not (platform.system() == "Windows" or platform.system() == "Darwin")) and  ('PyQt5.QtDBus' in sys.modules):
            self.inhibitor = self._get_inhibitor()
            if (self.inhibitor != None):
                self.inhibitor.inhibit()

    def release_wakelock(self):
        if platform.system() == "Windows":
            ctypes.windll.kernel32.SetThreadExecutionState(self.ES_CONTINUOUS)
        if platform.system() == "Darwin":
            if not self._macos_modules_available():
                return
            self._PMerrcode = self._IOPMAssertionRelease(self._PMassertID)
            self._PMassertID.value = 0
            self._PMassertion = None

class DBusSystemInhibitor:

    def __init__(self,name,path,interface,method=["Inhibit"]):
        self.name = name
        self.path = path
        self.interface_name = interface
        self.method = method
        self.cookie = None
        self.APPNAME = "GOGRepo Gamma"
        self.REASON = "Using Internet and USB Connection"
        bus = PyQt5.QtDBus.QDBusConnection.systemBus()
        introspection = PyQt5.QtDBus.QDBusInterface(self.name,self.path,"org.freedesktop.DBus.Introspectable",bus)
        serviceIntrospection = xml.etree.ElementTree.fromstring(PyQt5.QtDBus.QDBusReply(introspection.call("Introspect")).value())
        methodExists = False;
        for interface in serviceIntrospection.iter("interface"):
            if interface.get('name') == self.interface_name:
                for method in interface.iter("method"):
                    if method.get('name') == self.method[0]:
                        methodExists = True
        if not methodExists:
            raise AttributeError(self.interface_name + "has no method " + self.method[0])
        self.iface = PyQt5.QtDBus.QDBusInterface(self.name,self.path,self.interface_name,bus)

    def inhibit(self):
        if self.cookie is None:
            reply = PyQt5.QtDBus.QDBusReply(self.iface.call(self.method[0],"idle",self.APPNAME, self.REASON,"block"))
            if reply.isValid():
                self.cookie = reply.value()

    def uninhibit(self):
        if (self.cookie is not None):
            pass #It's not possible to release this file handle in QtDBus (since the QDUnixFileDescriptor is a copy). The file handle is automatically released when the program exits.




class DBusSessionInhibitor:
    def __init__(self,name, path, interface, methods=["Inhibit", "UnInhibit"] ):
        self.name = name
        self.path = path
        self.interface_name = interface
        self.methods = methods
        self.cookie = None
        self.APPNAME = "GOGRepo Gamma"
        self.REASON = "Using Internet and USB Connection"

        bus = PyQt5.QtDBus.QDBusConnection.sessionBus()
        self.iface = PyQt5.QtDBus.QDBusInterface(self.name,self.path,self.interface_name,bus)


    def inhibit(self):
        if self.cookie is None:
            self.cookie = PyQt5.QtDbus.QDBusReply(self.iface.call(self.methods[0],self.APPNAME, self.REASON)).value()

    def uninhibit(self):
        if self.cookie is not None:
            self.iface.call(self.methods[1],self.cookie)
            self.cookie = None

class GnomeSessionInhibitor(DBusSessionInhibitor):
    TOPLEVEL_XID = 0
    INHIBIT_SUSPEND = 4

    def __init__(self):
        DBusSessionInhibitor.__init__(self, 'org.gnome.SessionManager',
                                '/org/gnome/SessionManager',
                                "org.gnome.SessionManager",
                                ["Inhibit", "Uninhibit"])

    def inhibit(self):
        if self.cookie is None:
            self.cookie = PyQt5.QtDbus.QDBusReply(self.iface.call(self.methods[0],self.APPNAME,GnomeSessionInhibitor.TOPLEVEL_XID, self.REASON),GnomeSessionInhibitor.INHIBIT_SUSPEND).value()



if __name__ == "__main__":
    exit_if_config_error(sys.argv)          # before the wakelock, the config file check and everything else: as when the import ended the program
    start_logging()                         # the console handler, the stdout setting, the config warnings and the exit hook: what the import used to do
    exit_status = 0
    wakelock = None             # not made yet: if Wakelock() itself fails, the finally below must not fail as well and hide the real error
    try:
        wakelock = Wakelock()
        wakelock.take_wakelock()
        ensure_config_file()
        exit_status = main(process_argv(sys.argv))
        info('exiting...')
    except KeyboardInterrupt:
        run_report.log(interrupted=True)
        info('exiting...')
        sys.exit(1)
    except SystemExit:
        raise
    except TokenPasswordError as e:
        error('%s' % e)         # no traceback: it is not a program error
        error("If you have forgotten the password, delete %s and run the login command again." % TOKEN_FILENAME)
        sys.exit(1)
    except TokenModuleMissing as e:
        error('%s' % e)         # no traceback: the message says what to install
        sys.exit(1)
    except TokenFileError as e:
        error('%s' % e)         # no traceback: the file is damaged, not the program
        error('Delete %s and run the login command again, or restore a copy of it.' % TOKEN_FILENAME)
        sys.exit(1)
    except requests.exceptions.RequestException as e:
        log_fatal_request_error(e)      # a network problem: a friendly line instead of a traceback (the traceback with -debug)
        sys.exit(1)
    except Exception:
        log_exception('fatal...')
        sys.exit(1)
    finally:
        if wakelock is not None:
            wakelock.release_wakelock()
    if exit_status:
        sys.exit(exit_status)     # 1: the run finished but something failed (listed in the summary)
