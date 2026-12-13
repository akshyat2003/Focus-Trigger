-- Queued request paths may not contain "." or ".." segments. The hub's own
-- allow-list already refuses them; this keeps them out of the queue too.
alter table public.hub_requests
  add constraint hub_requests_path_no_dot_segments check (path !~ '(^|/)\.\.?(/|$)');
