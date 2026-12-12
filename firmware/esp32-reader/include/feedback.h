#pragma once

#include <cstdint>

namespace focustag {

enum class FeedbackPattern {
    IDLE = 0,
    TAP_SUCCESS = 1,  // Green LED + 1 beep
    TAP_FAILURE = 2   // Red LED + 2 beeps
};

struct FeedbackOutputState {
    bool green_led_on = false;
    bool red_led_on = false;
    bool buzzer_on = false;
};

/**
 * Non-blocking controller for Red/Green LEDs and Buzzer feedback.
 * - TAP_SUCCESS: Green LED on for 1500 ms, 1 buzzer beep (150 ms).
 * - TAP_FAILURE: Red LED on for 1500 ms, 2 buzzer beeps (120 ms ON, 100 ms OFF, 120 ms ON).
 */
class FeedbackController {
public:
    void trigger_success(uint64_t now_ms);
    void trigger_failure(uint64_t now_ms);
    void update(uint64_t now_ms);

    FeedbackOutputState state() const { return state_; }
    FeedbackPattern active_pattern() const { return pattern_; }

private:
    static constexpr uint64_t LED_DURATION_MS = 1500;
    static constexpr uint64_t SUCCESS_BEEP_MS = 150;
    static constexpr uint64_t FAIL_BEEP1_END_MS = 120;
    static constexpr uint64_t FAIL_BEEP2_START_MS = 220;
    static constexpr uint64_t FAIL_BEEP2_END_MS = 340;

    FeedbackPattern pattern_ = FeedbackPattern::IDLE;
    uint64_t start_ms_ = 0;
    FeedbackOutputState state_{};
};

}  // namespace focustag
