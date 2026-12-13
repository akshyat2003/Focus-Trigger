#include <unity.h>
#include "event_logic.h"

using focustag::NfcTapEvent;
using focustag::ReaderEventLogic;

void test_first_tap_emits_unique_event() {
    ReaderEventLogic logic("reader-a", 1500, 16);
    NfcTapEvent ev;
    TEST_ASSERT_TRUE(logic.on_card_detected("abcd1234", 1000, ev));
    TEST_ASSERT_EQUAL_STRING("reader-a", ev.reader_id.c_str());
    TEST_ASSERT_FALSE(ev.is_offline_replay);
    TEST_ASSERT_TRUE(ev.event_id.find("reader-a-1000-") == 0);
}

void test_continuous_hold_is_suppressed() {
    ReaderEventLogic logic("reader-a", 1500, 16);
    NfcTapEvent ev;
    TEST_ASSERT_TRUE(logic.on_card_detected("abcd1234", 1000, ev));
    TEST_ASSERT_FALSE(logic.on_card_detected("abcd1234", 1200, ev));
    TEST_ASSERT_FALSE(logic.on_card_detected("abcd1234", 2000, ev));

    // After field goes idle past debounce window, next presentation is a new tap.
    logic.on_field_idle(3600);
    NfcTapEvent ev2;
    TEST_ASSERT_TRUE(logic.on_card_detected("abcd1234", 3700, ev2));
    TEST_ASSERT_NOT_EQUAL(0, ev.event_id.compare(ev2.event_id));
}

void test_offline_queue_marks_replay_and_bounds_size() {
    ReaderEventLogic logic("reader-a", 1500, 2);
    NfcTapEvent e1, e2, e3;
    logic.on_card_detected("card1111", 100, e1);
    logic.on_card_detected("card2222", 200, e2);
    logic.on_card_detected("card3333", 300, e3);

    TEST_ASSERT_TRUE(logic.enqueue_offline(e1));
    TEST_ASSERT_TRUE(logic.enqueue_offline(e2));
    TEST_ASSERT_TRUE(logic.enqueue_offline(e3));
    TEST_ASSERT_EQUAL_UINT32(2, logic.queue_size());

    NfcTapEvent head;
    TEST_ASSERT_TRUE(logic.peek_offline(head));
    TEST_ASSERT_EQUAL_STRING("card2222", head.card_uid_hash.c_str());
    TEST_ASSERT_TRUE(head.is_offline_replay);
}

void test_backoff_is_bounded() {
    TEST_ASSERT_EQUAL_UINT64(1000, ReaderEventLogic::compute_backoff_ms(0, 1000, 60000));
    TEST_ASSERT_EQUAL_UINT64(4000, ReaderEventLogic::compute_backoff_ms(2, 1000, 60000));
    TEST_ASSERT_EQUAL_UINT64(60000, ReaderEventLogic::compute_backoff_ms(10, 1000, 60000));
}

int main(int, char**) {
    UNITY_BEGIN();
    RUN_TEST(test_first_tap_emits_unique_event);
    RUN_TEST(test_continuous_hold_is_suppressed);
    RUN_TEST(test_offline_queue_marks_replay_and_bounds_size);
    RUN_TEST(test_backoff_is_bounded);
    return UNITY_END();
}
