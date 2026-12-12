#include "event_logic.h"

#include <algorithm>
#include <sstream>
#include <iomanip>

namespace focustag {

ReaderEventLogic::ReaderEventLogic(
    std::string reader_id,
    uint64_t debounce_ms,
    size_t max_queue_size
)
    : reader_id_(std::move(reader_id)),
      debounce_ms_(debounce_ms),
      max_queue_size_(max_queue_size) {}

bool ReaderEventLogic::on_card_detected(
    const std::string& card_uid_hash,
    uint64_t now_ms,
    NfcTapEvent& out_event
) {
    if (card_uid_hash.empty()) {
        return false;
    }

    // Suppress continuous hold or rapid bounce for the same card.
    if (card_latched_ && card_uid_hash == active_card_hash_) {
        last_seen_ms_ = now_ms;
        return false;
    }

    if (card_uid_hash == active_card_hash_ && (now_ms - last_seen_ms_) < debounce_ms_) {
        last_seen_ms_ = now_ms;
        card_latched_ = true;
        return false;
    }

    active_card_hash_ = card_uid_hash;
    last_seen_ms_ = now_ms;
    card_latched_ = true;

    out_event.event_id = generate_event_id(card_uid_hash, now_ms);
    out_event.reader_id = reader_id_;
    out_event.card_uid_hash = card_uid_hash;
    out_event.device_uptime_ms = now_ms;
    out_event.is_offline_replay = false;
    out_event.attempt_count = 0;
    return true;
}

void ReaderEventLogic::on_field_idle(uint64_t now_ms) {
    if (card_latched_ && (now_ms - last_seen_ms_) >= debounce_ms_) {
        card_latched_ = false;
    }
}

bool ReaderEventLogic::enqueue_offline(const NfcTapEvent& event) {
    if (max_queue_size_ == 0) {
        return false;
    }
    if (queue_.size() >= max_queue_size_) {
        // Drop oldest to preserve bounded flash/RAM usage while keeping newest events.
        queue_.pop_front();
    }
    NfcTapEvent queued = event;
    queued.is_offline_replay = true;
    queue_.push_back(std::move(queued));
    return true;
}

bool ReaderEventLogic::peek_offline(NfcTapEvent& out_event) const {
    if (queue_.empty()) {
        return false;
    }
    out_event = queue_.front();
    return true;
}

bool ReaderEventLogic::pop_offline() {
    if (queue_.empty()) {
        return false;
    }
    queue_.pop_front();
    return true;
}

void ReaderEventLogic::mark_oldest_attempt(uint64_t /*now_ms*/) {
    if (!queue_.empty()) {
        queue_.front().attempt_count += 1;
    }
}

uint64_t ReaderEventLogic::compute_backoff_ms(
    uint32_t attempt_count,
    uint64_t base_ms,
    uint64_t max_ms
) {
    uint32_t shift = std::min<uint32_t>(attempt_count, 10);
    uint64_t delay = base_ms << shift;
    return std::min(delay, max_ms);
}

std::string ReaderEventLogic::generate_event_id(
    const std::string& card_uid_hash,
    uint64_t now_ms
) {
    ++sequence_;
    std::ostringstream oss;
    oss << reader_id_ << "-" << now_ms << "-" << std::setw(6) << std::setfill('0') << sequence_
        << "-" << card_uid_hash.substr(0, 8);
    return oss.str();
}

}  // namespace focustag
