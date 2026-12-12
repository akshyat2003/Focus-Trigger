#pragma once

#include <cstdint>
#include <deque>
#include <string>
#include <vector>

namespace focustag {

struct NfcTapEvent {
    std::string event_id;
    std::string reader_id;
    std::string card_uid_hash;
    uint64_t device_uptime_ms = 0;
    bool is_offline_replay = false;
    uint32_t attempt_count = 0;
};

/**
 * Handles NFC card presentation debouncing, continuous-hold deduplication,
 * stable event_id generation, and bounded offline queuing.
 */
class ReaderEventLogic {
public:
    ReaderEventLogic(
        std::string reader_id,
        uint64_t debounce_ms = 1500,
        size_t max_queue_size = 256
    );

    /**
     * Evaluate a raw card detection at `now_ms`.
     * Returns true and populates `out_event` if this is a new logical tap.
     * Returns false if suppressed as a continuous hold or within debounce window.
     */
    bool on_card_detected(
        const std::string& card_uid_hash,
        uint64_t now_ms,
        NfcTapEvent& out_event
    );

    /**
     * Call periodically when no card is present in the RF field so the
     * continuous-hold latch resets after `debounce_ms`.
     */
    void on_field_idle(uint64_t now_ms);

    bool enqueue_offline(const NfcTapEvent& event);
    bool peek_offline(NfcTapEvent& out_event) const;
    bool pop_offline();
    void mark_oldest_attempt(uint64_t now_ms);
    size_t queue_size() const { return queue_.size(); }

    /**
     * Compute bounded exponential backoff with deterministic jitter seed.
     */
    static uint64_t compute_backoff_ms(uint32_t attempt_count, uint64_t base_ms = 1000, uint64_t max_ms = 60000);

private:
    std::string generate_event_id(const std::string& card_uid_hash, uint64_t now_ms);

    std::string reader_id_;
    uint64_t debounce_ms_;
    size_t max_queue_size_;

    std::string active_card_hash_;
    uint64_t last_seen_ms_ = 0;
    bool card_latched_ = false;
    uint64_t sequence_ = 0;

    std::deque<NfcTapEvent> queue_;
};

}  // namespace focustag
