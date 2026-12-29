"""Protected-site checks must look at the tab an action targets.

Run with: python3 -m unittest discover tests
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_HOME = tempfile.TemporaryDirectory()
with mock.patch.dict(os.environ, {'HOME': _HOME.name}):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'mcp-server'))
    import safety
    import server

BANK = 'https://www.paypal.com/myaccount'
OTHER = 'https://example.com/'


class GuardTargetTab(unittest.TestCase):

    def setUp(self):
        guard = safety.SafetyGuard()
        guard.config.update(protected_approval='token', audit_log=False)
        guard.note_url({'url': OTHER})
        patcher = mock.patch.object(server, 'get_safety_guard', return_value=guard)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.guard = guard
        self.tabs = {1: OTHER, 2: BANK}
        self.active = 1
        self.sent = []
        self.handler = server.MCPHTTPHandler.__new__(server.MCPHTTPHandler)
        self.handler._dispatch_action = self.dispatch

    def dispatch(self, action, tab_id, arguments):
        self.sent.append(action)
        if action == 'getTabInfo':
            if tab_id not in self.tabs:
                return {'success': False, 'error': f'Invalid tab ID: {tab_id}'}
            return {'success': True, 'tab': {'id': tab_id, 'url': self.tabs[tab_id]}}
        if action == 'getTabs':
            return {'success': True, 'tabs': [
                {'id': i, 'url': url, 'active': i == self.active} for i, url in self.tabs.items()]}
        return {'success': True}

    def click(self, **arguments):
        return self.handler.execute_tool('browser_click', {'selector': '#pay', **arguments})

    def test_other_tab_on_protected_site(self):
        self.assertTrue(self.click(tab_id=2).get('confirmation_required'))
        self.assertNotIn('click', self.sent)

    def test_user_switched_to_protected_site(self):
        self.active = 2
        self.assertTrue(self.click().get('confirmation_required'))
        self.assertNotIn('click', self.sent)

    def test_confirmed_action_runs(self):
        token = self.click(tab_id=2)['confirm_token']
        self.assertTrue(self.click(tab_id=2, confirm_token=token)['success'])
        self.assertIn('click', self.sent)

    def test_unprotected_tab_after_protected_one(self):
        self.guard.note_url({'url': BANK})
        self.assertTrue(self.click(tab_id=1)['success'])

    def test_unknown_tab_is_refused(self):
        self.assertFalse(self.click(tab_id=9)['success'])
        self.assertNotIn('click', self.sent)

    def test_headless(self):
        with mock.patch.object(server, 'HEADLESS_MODE', True):
            self.assertTrue(self.click(tab_id=2).get('confirmation_required'))
            self.assertTrue(self.click(tab_id=1)['success'])
        self.assertNotIn('getTabInfo', self.sent)

    def test_no_lookup_when_not_needed(self):
        self.handler.execute_tool('browser_get_text', {'tab_id': 2})
        self.handler.execute_tool('browser_navigate', {'url': OTHER})
        self.guard.config['confirm_protected_actions'] = False
        self.click(tab_id=2)
        self.assertEqual(self.sent, ['getText', 'navigate', 'click'])


if __name__ == '__main__':
    unittest.main()
