#include "feedback.h"

namespace focustag {

void FeedbackController::trigger_success(uint64_t now_ms) {
    pattern_ = FeedbackPattern::TAP_SUCCESS;
    start_ms_ = now_ms;
    update(now_ms);
}

void FeedbackController::trigger_failure(uint64_t now_ms) {
    pattern_ = FeedbackPattern::TAP_FAILURE;
    start_ms_ = now_ms;
    update(now_ms);
}

void FeedbackController::update(uint64_t now_ms) {
    if (pattern_ == FeedbackPattern::IDLE) {
        state_ = {};
        return;
    }

    uint64_t elapsed = now_ms - start_ms_;
    if (elapsed >= LED_DURATION_MS) {
        pattern_ = FeedbackPattern::IDLE;
        state_ = {};
        return;
    }

    if (pattern_ == FeedbackPattern::TAP_SUCCESS) {
        state_.green_led_on = true;
        state_.red_led_on = false;
        state_.buzzer_on = (elapsed < SUCCESS_BEEP_MS);
    } else if (pattern_ == FeedbackPattern::TAP_FAILURE) {
        state_.green_led_on = false;
        // Blink Red LED twice in sync with failure feedback, then hold briefly.
        bool blink1 = (elapsed < 250);
        bool blink2 = (elapsed >= 400 && elapsed < 650);
        bool blink3 = (elapsed >= 800);
        state_.red_led_on = (blink1 || blink2 || blink3);
        bool beep1 = (elapsed < FAIL_BEEP1_END_MS);
        bool beep2 = (elapsed >= FAIL_BEEP2_START_MS && elapsed < FAIL_BEEP2_END_MS);
        state_.buzzer_on = (beep1 || beep2);
    }
}

}  // namespace focustag
