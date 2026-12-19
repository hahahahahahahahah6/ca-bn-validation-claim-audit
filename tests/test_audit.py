import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from ca_bn_validation_claim_audit.audit import audit, claims, evidence, prose

class AuditTests(unittest.TestCase):
    def test_claims(self):
        for subject in ('Canadian Business Number', 'Canada Business Number', 'CA BN', 'BN validation', 'BN15'):
            self.assertEqual(claims('We validate ' + subject), (True, False))
            self.assertEqual(claims('We do not check ' + subject), (False, True))
        self.assertEqual(claims(prose('```\nvalidate CA BN\n```\n~~~\ncheck BN\n~~~')), (False, False))
        self.assertEqual(claims('We validate business number'), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.ca.bn\nstdnum.ca.bn.validate(x)', 'import stdnum.ca.bn as c\nc.is_valid(x)', 'from stdnum.ca import bn as c\nc.validate(x)', 'from stdnum.ca.bn import validate as v\nv(x)', 'validate_ca_bn(x)', 'is_valid_ca_bn(x)', 'check_ca_bn(x)', 'verify_ca_bn(x)', 'validate_canadian_bn(x)', 'validate_bn(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.ca.bn import validate\nvalidate = other\nvalidate(x)', 'from stdnum.ca import bn as c\nc = other\nc.validate(x)', 'import stdnum.ca.sin\nstdnum.ca.sin.validate(x)', 'import stdnum.br.cpf as c\nc.validate(x)', 'from stdnum.ca.sin import validate as validate_bn\nvalidate_bn(x)', 'broken !'):
            self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate Canadian Business Number.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.ca.bn import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'ca_bn_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-ca-bn-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'README.md').write_text('It does not validate Canadian Business Number.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            (root / 'app.py').write_text('from stdnum.ca.bn import is_valid\nis_valid(x)\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-ca-bn-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(subprocess.run([sys.executable, '-m', 'ca_bn_validation_claim_audit', 'audit', str(root / 'missing')], env=env, capture_output=True).returncode, 1)

    def test_self_audit_and_version(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-m', 'ca_bn_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))

@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_interface(self):
        from stdnum.ca import bn as m
        for name in ('validate', 'is_valid', 'compact'):
            self.assertTrue(callable(getattr(m, name)))
        for name in ('format', 'calc_check_digits', 'calc_check_digit', 'checksum', 'info', 'split', 'mask'):
            self.assertFalse(hasattr(m, name))

    def test_valid_and_compact(self):
        from stdnum.ca import bn as m
        for value, expected in (('12302 6635','123026635'), ('123026635','123026635'), ('123-026-635','123026635'), ('１２３０２６６３５','123026635'), ('12302 6635 RC 0001','123026635RC0001'), ('123026635RC0001','123026635RC0001'), ('123026635RM0002','123026635RM0002'), ('123026635RP1234','123026635RP1234'), ('123026635RT9999','123026635RT9999'), ('000000000','000000000')):
            self.assertEqual(m.validate(value), expected)
            self.assertTrue(m.is_valid(value))
        for value, expected in (('abcdefghijk','abcdefghijk'), ('',''), ('123.026.635','123.026.635'), (' =_/\\ ','=_/\\')):
            self.assertEqual(m.compact(value), expected)

    def test_errors(self):
        from stdnum.ca import bn as m
        from stdnum.exceptions import InvalidFormat, InvalidLength, InvalidChecksum, InvalidComponent
        for exc, values in ((InvalidChecksum, ('123456783','111111111')), (InvalidFormat, ('12345678Z','123026635 RC 00A1')), (InvalidComponent, ('123026635XX0001','123026635rc0001')), (InvalidLength, ('','abc','12302663','1230266350','123026635RC001','123026635RC00001','123.026.635','123/026/635','123_026_635','123026635='))):
            for value in values:
                with self.subTest(value=value):
                    with self.assertRaises(exc):
                        m.validate(value)
                    self.assertFalse(m.is_valid(value))
