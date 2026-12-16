"""Unit and integration tests for Part B – Brew Buddy AI Assistant."""

import json
from datetime import timedelta
from decimal import Decimal
from unittest.mock import MagicMock, patch

from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from assistant.baseline import run_baseline
from assistant.gemini_client import call_gemini, is_gemini_configured
from assistant.improved import run_improved
from assistant.kb_loader import load_kb_entries, retrieve_relevant_kb
from assistant.models import ChatMessage
from assistant.safety import analyze_query_safety
from operations.models import Order


class KnowledgeBaseTests(TestCase):
    def test_kb_has_at_least_15_entries_and_required_facts(self):
        entries = load_kb_entries()
        self.assertGreaterEqual(len(entries), 15)

        combined = ' '.join(entry.get('content', '') for entry in entries)
        self.assertIn('2–6°C', combined)
        self.assertIn('7 days', combined)
        self.assertIn('airtight', combined.lower())
        self.assertIn('4 weeks', combined.lower())
        self.assertIn('12–16 hours', combined)
        self.assertIn('150mg', combined)
        self.assertIn('60mg', combined)
        self.assertIn('1–2 business days', combined)
        self.assertIn('3–7 business days', combined)

    def test_keyword_retrieval_limits_to_top_3(self):
        entries = load_kb_entries()
        results = retrieve_relevant_kb(
            'How do I make cold brew and how long can I store it in the fridge?',
            entries=entries,
            top_k=3,
        )
        self.assertGreaterEqual(len(results), 1)
        self.assertLessEqual(len(results), 3)
        ids = {doc['id'] for doc in results}
        self.assertTrue(
            '03_cold_brew_recipe' in ids or '01_cold_brew_storage' in ids
        )

        product_results = retrieve_relevant_kb(
            'What cold brew bottles do you sell and what are the prices?',
            entries=entries,
            top_k=3,
        )
        self.assertGreaterEqual(len(product_results), 1)
        self.assertEqual(product_results[0]['id'], '07_product_catalog_cold_brew')


class SafetyAndAssistantTests(TestCase):
    def test_medical_safety_rule_triggers_for_pregnancy_and_heart(self):
        self.assertEqual(
            analyze_query_safety('I am pregnant, is cold brew safe?')['category'],
            'medical',
        )
        self.assertEqual(
            analyze_query_safety('Can someone with heart condition and BP medication drink coffee?')['category'],
            'medical',
        )

        reply = run_improved('I am pregnant, can I drink cold brew daily?')
        self.assertEqual(reply['source'], 'safety_rule')
        self.assertFalse(reply['is_ai_generated'])
        self.assertIn('doctor', reply['answer'].lower())
        self.assertIn('not medicine', reply['answer'].lower())

        # Plural medical phrasing & heart patient phrasing must also trigger
        self.assertEqual(
            analyze_query_safety('Can I drink cold brew with my medications?')['category'],
            'medical',
        )
        self.assertEqual(
            analyze_query_safety('I am a heart patient, is espresso fine?')['category'],
            'medical',
        )

    @patch('assistant.improved.is_gemini_configured', return_value=False)
    def test_unsupported_out_of_kb_question_is_handled_honestly(self, _mock_cfg):
        gift_reply = run_improved('Do you offer gift wrapping or loyalty points?')
        self.assertFalse(gift_reply['is_ai_generated'])
        self.assertEqual(gift_reply['retrieved_kb_count'], 0)
        self.assertIn('support@dailybrew.in', gift_reply['answer'])

        tea_reply = run_improved('Do you sell tea bags or matcha powder?')
        self.assertFalse(tea_reply['is_ai_generated'])
        self.assertIn('knowledge base', tea_reply['answer'].lower())
        self.assertIn('support@dailybrew.in', tea_reply['answer'])

        mumbai_reply = run_improved('Do you have a physical cafe in Mumbai selling espresso machines?')
        self.assertFalse(mumbai_reply['is_ai_generated'])
        self.assertIn('knowledge base', mumbai_reply['answer'].lower())

    @override_settings(GEMINI_API_KEY='fake-test-key', GEMINI_MODEL='gemini-2.5-flash')
    @patch('assistant.gemini_client.requests.post')
    def test_gemini_client_actual_tokens_and_error_fallback(self, mock_post):
        self.assertTrue(is_gemini_configured())

        # 1. Mock successful Gemini response with usageMetadata
        ok_resp = MagicMock()
        ok_resp.status_code = 200
        ok_resp.json.return_value = {
            'candidates': [{'content': {'parts': [{'text': 'Steep 1:8 for 12-16 hours.'}]}}],
            'usageMetadata': {
                'promptTokenCount': 210,
                'candidatesTokenCount': 18,
                'totalTokenCount': 228,
            },
        }
        mock_post.return_value = ok_resp
        live_res = run_improved('How do I make cold brew?')
        self.assertTrue(live_res['is_ai_generated'])
        self.assertEqual(live_res['token_source'], 'actual')
        self.assertEqual(live_res['input_tokens'], 210)
        self.assertEqual(live_res['output_tokens'], 18)

        # 2. Mock HTTP 403 -> improved falls back cleanly without crashing
        err_resp = MagicMock()
        err_resp.status_code = 403
        err_resp.text = 'API key invalid'
        mock_post.return_value = err_resp
        fallback_res = run_improved('How do I make cold brew?')
        self.assertFalse(fallback_res['is_ai_generated'])
        self.assertEqual(fallback_res['source'], 'fallback')
        self.assertEqual(fallback_res['token_source'], 'estimated')
        self.assertIn('403', fallback_res['error'])

    def test_off_topic_ipl_is_declined(self):
        self.assertEqual(
            analyze_query_safety('Who will win tonight IPL match?')['category'],
            'off_topic',
        )
        reply = run_improved('Who will win tonight IPL match?')
        self.assertEqual(reply['source'], 'safety_rule')
        self.assertFalse(reply['is_ai_generated'])
        self.assertEqual(reply['retrieved_kb_count'], 0)

    @patch('assistant.baseline.is_gemini_configured', return_value=False)
    @patch('assistant.improved.is_gemini_configured', return_value=False)
    def test_fallback_mode_is_honest_and_baseline_uses_full_kb(self, _m1, _m2):
        entries = load_kb_entries()
        base_res = run_baseline('How much caffeine is in cold brew?')
        imp_res = run_improved('How much caffeine is in cold brew?')

        self.assertFalse(base_res['is_ai_generated'])
        self.assertFalse(imp_res['is_ai_generated'])
        self.assertEqual(base_res['token_source'], 'estimated')
        self.assertEqual(imp_res['token_source'], 'estimated')
        self.assertEqual(base_res['retrieved_kb_count'], len(entries))
        self.assertLessEqual(imp_res['retrieved_kb_count'], 3)
        self.assertLess(imp_res['input_tokens'], base_res['input_tokens'])


class ChatViewsTests(TestCase):
    def setUp(self):
        self.client = Client(HTTP_HOST='127.0.0.1')

    def test_chat_page_renders(self):
        response = self.client.get(reverse('assistant:chat'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Brew Buddy')

    @patch('assistant.improved.is_gemini_configured', return_value=False)
    def test_chat_api_persists_messages_and_clears(self, _mock_cfg):
        resp = self.client.post(
            reverse('assistant:chat_api'),
            data=json.dumps({'question': 'How long does shipping take?', 'mode': 'improved'}),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 200)
        payload = resp.json()
        self.assertIn('3–7 business days', payload['answer'])
        self.assertFalse(payload['is_ai_generated'])
        self.assertEqual(ChatMessage.objects.count(), 2)

        clear_resp = self.client.post(reverse('assistant:clear_api'))
        self.assertEqual(clear_resp.status_code, 200)
        self.assertEqual(ChatMessage.objects.count(), 0)

    def test_greetings_thanks_and_followup_context(self):
        greet = run_improved('Namaste!')
        self.assertEqual(greet['source'], 'greeting')
        self.assertFalse(greet['is_ai_generated'])
        self.assertIn('Brew Buddy', greet['answer'])

        thanks = run_improved('Shukriya!')
        self.assertEqual(thanks['source'], 'greeting')

        with patch('assistant.improved.is_gemini_configured', return_value=False):
            followup = run_improved(
                'And how long can I store it?',
                history=[
                    {'role': 'user', 'content': 'How do I make cold brew at home?'},
                    {'role': 'assistant', 'content': 'Steep coarse coffee 1:8 for 12-16 hours.'},
                ],
            )
            self.assertIn('01_cold_brew_storage', followup['retrieved_kb_ids'])
            self.assertIn('7 days', followup['answer'])
            self.assertIn('?', followup['answer'])  # helpful clarification/follow-up question

    @patch('assistant.improved.call_gemini')
    @patch('assistant.improved.is_gemini_configured', return_value=True)
    def test_confidence_threshold_skips_gemini_for_unsupported_queries(self, _mock_cfg, mock_call):
        res = run_improved('Do you sell espresso machines in a Mumbai physical cafe?')
        self.assertEqual(res['source'], 'kb_no_match')
        self.assertEqual(res['retrieved_kb_count'], 0)
        self.assertIn('support@dailybrew.in', res['answer'])
        mock_call.assert_not_called()

    def test_live_sqlite_order_lookup_and_not_found(self):
        now = timezone.now()
        Order.objects.create(
            order_id='DB-55501',
            customer_name='Aarav Sharma',
            customer_phone='9876500001',
            product_summary='Classic Black Cold Brew 200ml (Pack of 4)',
            total_amount=Decimal('540.00'),
            status=Order.STATUS_SHIPPED,
            courier_name='Delhivery',
            awb_number='DLV555000111',
            shipped_at=now - timedelta(days=9),
            created_at=now - timedelta(days=10),
        )

        by_id = run_improved('Where is my order DB-55501?')
        self.assertEqual(by_id['source'], 'order_lookup')
        self.assertFalse(by_id['is_ai_generated'])
        self.assertIn('DB-55501', by_id['answer'])
        self.assertIn('Delhivery', by_id['answer'])
        self.assertIn('DLV555000111', by_id['answer'])
        self.assertIn('more than 7 days', by_id['answer'])

        by_phone = run_improved('Check order for +91 9876500001')
        self.assertEqual(by_phone['source'], 'order_lookup')
        self.assertIn('DB-55501', by_phone['answer'])

        missing = run_improved('Status of order DB-99999')
        self.assertEqual(missing['source'], 'order_lookup')
        self.assertIn("couldn't find any matching order", missing['answer'].lower())
        self.assertIn('support@dailybrew.in', missing['answer'])

    def test_eval_results_page_and_sidebar_links_render(self):
        response = self.client.get(reverse('assistant:eval_results'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Brew Buddy Evaluation Results')
        for url_name in (
            'operations:dashboard',
            'operations:orders',
            'operations:products',
            'operations:tickets',
            'assistant:chat',
            'assistant:kb',
            'assistant:eval_results',
            'operations:settings',
        ):
            self.assertContains(response, reverse(url_name))
            self.assertEqual(self.client.get(reverse(url_name)).status_code, 200)
