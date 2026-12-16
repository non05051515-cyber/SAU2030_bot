import os
import tempfile
import unittest

os.environ['GROUP_NOTICE_DB_PATH'] = tempfile.mktemp(suffix='.sqlite3')
import group_notifications as g


class GroupNoticeTests(unittest.TestCase):
    def test_purchase_text_anonymised(self):
        text = g.purchase_text('ChatGPT <Plus>', 3, 'Mini App')
        self.assertIn('New Purchase!', text)
        self.assertIn('User: <b>**</b>', text)
        self.assertIn('ChatGPT &lt;Plus&gt;', text)
        self.assertIn('QTY: <b>3</b>', text)
        self.assertIn('Thank you for choosing us', text)
        self.assertIn('Via: <b>Mini App</b>', text)

    def test_topup_text(self):
        text = g.event_text({'kind': 'topup', 'amount': 50, 'method': 'Telegram Stars', 'via': 'bot'})
        self.assertIn('Amount: <b>50 SAR</b>', text)
        self.assertIn('Method: <b>Telegram Stars</b>', text)
        self.assertIn('Processed automatically', text)
        self.assertIn('Via: <b>Bot chat</b>', text)

    def test_buttons_green_and_links(self):
        row = g.buttons()['inline_keyboard'][0]
        self.assertEqual([b['text'] for b in row], ['Buy via bot', 'Open Mini App', 'Open the site'])
        self.assertEqual(row[0]['url'], 'https://t.me/SAU2030_bot')
        self.assertEqual(row[2]['url'], 'https://soqid.app')
        self.assertTrue(all(b['style'] == 'success' for b in row))

    def test_idempotent_send(self):
        sent = []
        sender = lambda text, markup: sent.append(text) or True
        event = {'key': 'test-order-1', 'kind': 'purchase', 'product': 'X', 'qty': 1, 'via': 'mini'}
        self.assertTrue(g.handle_event(event, sender=sender)['ok'])
        self.assertTrue(g.handle_event(event, sender=sender).get('duplicate'))
        self.assertEqual(len(sent), 1)

    def test_rejection_allows_retry(self):
        def reject(text, markup):
            raise g.Rejected('chat not found')
        event = {'key': 'test-order-2', 'kind': 'purchase', 'product': 'X', 'qty': 1, 'via': 'bot'}
        self.assertFalse(g.handle_event(event, sender=reject)['ok'])
        self.assertTrue(g.handle_event(event, sender=lambda t, m: True)['ok'])

    def test_ambiguous_failure_never_duplicates(self):
        def boom(text, markup):
            raise TimeoutError()
        event = {'key': 'test-order-3', 'kind': 'purchase', 'product': 'X', 'qty': 1, 'via': 'bot'}
        self.assertFalse(g.handle_event(event, sender=boom)['ok'])
        self.assertTrue(g.handle_event(event, sender=lambda t, m: True).get('duplicate'))


if __name__ == '__main__':
    unittest.main()
