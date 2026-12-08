import unittest
from unittest.mock import patch

import animated_button_icons as icons
import bot


class AnimatedButtonIconTests(unittest.TestCase):
    def test_selects_only_animated_or_video_stickers(self):
        static, animated = icons.CANDIDATES['shop']
        video = icons.CANDIDATES['wallet'][0]
        self.assertEqual(icons.select_animated([
            {'custom_emoji_id': static},
            {'custom_emoji_id': animated, 'is_animated': True},
            {'custom_emoji_id': video, 'is_video': True},
        ]), {'shop': animated, 'wallet': video})

    def test_defaults_preserve_labels_actions_styles_and_manual_icons(self):
        original = {'inline_keyboard': [[
            {'text': 'إبلاغ عن مشكلة', 'callback_data': 'support', 'style': 'danger'},
            {'text': 'تواصل مع الدعم', 'callback_data': 'support'},
            {'text': '🛒 المنتجات', 'callback_data': 'products', 'icon_custom_emoji_id': '12345'},
            {'text': 'عرض جديد', 'url': 'https://example.com'},
        ]]}
        decorated = icons.decorate(original, {
            'warning': '1', 'support': '2', 'shop': '3', 'link': '4',
        })
        self.assertEqual([b['icon_custom_emoji_id'] for b in decorated['inline_keyboard'][0]],
                         ['1', '2', '12345', '4'])
        self.assertEqual(decorated['inline_keyboard'][0][2]['text'], 'المنتجات')
        for before, after in zip(original['inline_keyboard'][0], decorated['inline_keyboard'][0]):
            self.assertEqual({k: v for k, v in before.items() if k not in ('text', 'icon_custom_emoji_id')},
                             {k: v for k, v in after.items() if k not in ('text', 'icon_custom_emoji_id')})
        self.assertNotIn('icon_custom_emoji_id', original['inline_keyboard'][0][0])

    def test_reply_buttons_keep_the_text_used_to_dispatch_actions(self):
        original = {'keyboard': [['👛 Wallet', {'text': '🌐 اللغة / Language'}]], 'resize_keyboard': True}
        updated = icons.decorate(original, {'wallet': '10', 'language': '20'})
        self.assertTrue(updated['resize_keyboard'])
        self.assertEqual(updated['keyboard'][0], [
            {'text': 'Wallet', 'icon_custom_emoji_id': '10'},
            {'text': 'اللغة / Language', 'icon_custom_emoji_id': '20'},
        ])

        self.assertEqual(bot.MENU['Wallet'], bot.MENU['👛 Wallet'])
        self.assertEqual(bot.MENU['اللغة / Language'], bot.MENU['🌐 اللغة / Language'])

    def test_clean_labels_even_when_animated_icons_are_unavailable(self):
        original = {'inline_keyboard': [[
            {'text': '🇸🇦 العربية', 'callback_data': 'lang:ar'},
            {'text': 'Plan 👩🏽‍💻 | 49.99 ﷼ | 📦 10', 'callback_data': 'item:plan'},
            {'text': '🛒 ×2️⃣', 'callback_data': 'chooseqty:plan:2'},
        ]]}
        buttons = icons.decorate(original, {})['inline_keyboard'][0]
        self.assertEqual([button['text'] for button in buttons],
                         ['العربية', 'Plan | 49.99 ﷼ | 10', '×2'])

    def test_telegram_icon_rejection_retries_the_same_keyboard_without_icons(self):
        api = bot.API('test')
        api._animated_button_icons = {'payment': '10'}
        markup = {'inline_keyboard': [[{'text': 'Pay', 'pay': True, 'style': 'primary'}]]}
        rendered = []

        def request(method, **data):
            self.assertEqual(method, 'sendInvoice')
            rendered.append(data['reply_markup'])
            if len(rendered) == 1:
                api._errors.value = {'code': 400, 'description': 'Bad Request: BUTTON_TYPE_INVALID'}
                return None
            return {'message_id': 1}

        with patch.dict(bot.CONFIG, custom_icons_enabled=True), patch.object(api, '_request', request):
            self.assertEqual(api.call('sendInvoice', reply_markup=markup), {'message_id': 1})
        self.assertEqual(rendered[-1], markup)
        self.assertEqual(rendered[0]['inline_keyboard'][0][0],
                         {'text': 'Pay', 'pay': True, 'style': 'primary', 'icon_custom_emoji_id': '10'})
