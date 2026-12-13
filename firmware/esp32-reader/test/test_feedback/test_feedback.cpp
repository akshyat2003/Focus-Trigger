#include <unity.h>
#include "feedback.h"

using focustag::FeedbackController;
using focustag::FeedbackPattern;

void test_success_triggers_green_led_and_single_beep() {
    FeedbackController fc;
    fc.trigger_success(1000);

    // At t=1000: green ON, red OFF, buzzer ON (1st beep)
    TEST_ASSERT_EQUAL(FeedbackPattern::TAP_SUCCESS, fc.active_pattern());
    TEST_ASSERT_TRUE(fc.state().green_led_on);
    TEST_ASSERT_FALSE(fc.state().red_led_on);
    TEST_ASSERT_TRUE(fc.state().buzzer_on);

    // At t=1200 (200 ms elapsed): buzzer OFF, green LED still ON
    fc.update(1200);
    TEST_ASSERT_TRUE(fc.state().green_led_on);
    TEST_ASSERT_FALSE(fc.state().buzzer_on);

    // At t=2600 (1600 ms elapsed): all OFF, pattern IDLE
    fc.update(2600);
    TEST_ASSERT_EQUAL(FeedbackPattern::IDLE, fc.active_pattern());
    TEST_ASSERT_FALSE(fc.state().green_led_on);
    TEST_ASSERT_FALSE(fc.state().red_led_on);
    TEST_ASSERT_FALSE(fc.state().buzzer_on);
}

void test_failure_triggers_red_led_and_double_beep() {
    FeedbackController fc;
    fc.trigger_failure(2000);

    // At t=2050 (50 ms): red ON, buzzer ON (beep 1)
    fc.update(2050);
    TEST_ASSERT_TRUE(fc.state().red_led_on);
    TEST_ASSERT_FALSE(fc.state().green_led_on);
    TEST_ASSERT_TRUE(fc.state().buzzer_on);

    // At t=2150 (150 ms): gap between beeps -> buzzer OFF, red ON
    fc.update(2150);
    TEST_ASSERT_TRUE(fc.state().red_led_on);
    TEST_ASSERT_FALSE(fc.state().buzzer_on);

    // At t=2250 (250 ms): blink gap -> red OFF, buzzer ON (beep 2)
    fc.update(2250);
    TEST_ASSERT_FALSE(fc.state().red_led_on);
    TEST_ASSERT_TRUE(fc.state().buzzer_on);

    // At t=2450 (450 ms): red ON (blink 2), buzzer OFF
    fc.update(2450);
    TEST_ASSERT_TRUE(fc.state().red_led_on);
    TEST_ASSERT_FALSE(fc.state().buzzer_on);

    // At t=3600 (1600 ms): all OFF
    fc.update(3600);
    TEST_ASSERT_EQUAL(FeedbackPattern::IDLE, fc.active_pattern());
    TEST_ASSERT_FALSE(fc.state().red_led_on);
    TEST_ASSERT_FALSE(fc.state().buzzer_on);
}

int main(int, char**) {
    UNITY_BEGIN();
    RUN_TEST(test_success_triggers_green_led_and_single_beep);
    RUN_TEST(test_failure_triggers_red_led_and_double_beep);
    return UNITY_END();
}
