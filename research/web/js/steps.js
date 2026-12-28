// The nine stages and the steps inside each: one table for where an inbox item is decided,
// which stage it belongs to on screen and what kind of work it is.
// (plan: knowledge/roadmap/research-app-ui-frame-plan.md)

export const STAGES = [
  { id: 'brief', label: 'Place', screen: '' },
  { id: 'survey', label: 'Survey', screen: 'leads' },
  { id: 'roster', label: 'Roster', screen: 'roster' },
  { id: 'capture', label: 'Capture', screen: 'roster' },
  { id: 'extract', label: 'Extract', screen: 'roster' },
  { id: 'match', label: 'Match', screen: 'match' },
  { id: 'normalise', label: 'Normalise', screen: 'review' },
  { id: 'review', label: 'Review', screen: 'review' },
  { id: 'publish', label: 'Publish', screen: 'published' },
];

// kind: the inbox item's kind (research/stages/inbox.py), or null for a step no item stands for
// (such a step may carry an id of its own).
// link: the screen of the research where it is done (starting with # : a screen of its own).
// label: the step's name on screen (its own; the inbox words its items separately).
// work: decide | fill | tick | run. A stage with no row that needs a person is automatic.
// Audit findings are settled at Review; Verify is part of Publish; 'agents' is shared by every research.
export const STEPS = [
  { stage: 'brief', kind: null, link: '', work: 'fill', label: 'The place and its inbox' },
  { stage: 'survey', kind: 'leads_to_approve', link: 'leads?state=found', work: 'decide', label: 'Leads to approve' },
  { stage: 'survey', kind: 'books_to_buy', link: 'leads?kind=book_to_buy', work: 'decide', label: 'Guidebooks to buy' },
  { stage: 'survey', kind: 'sites_by_hand', link: 'leads?perm=unread', work: 'decide', label: 'Sites to read yourself' },
  { stage: 'survey', kind: 'permission_to_record', link: 'leads?perm=ask_first', work: 'decide', label: 'Permissions to record' },
  { stage: 'survey', kind: null, id: 'site_labels', link: 'sitelabels', work: 'decide', label: 'Site labels' },
  { stage: 'roster', kind: null, id: 'route_list', link: 'roster', work: 'tick', label: 'Route list' },
  { stage: 'roster', kind: 'same_name_routes', link: 'roster?show=same', work: 'decide', label: 'Same name: one route or two?' },
  { stage: 'roster', kind: 'names_to_decide', link: 'names', work: 'decide', label: 'Other names to decide' },
  { stage: 'capture', kind: 'search_budget', link: 'roster?stage=capture', work: 'run', label: 'Search budget' },
  { stage: 'capture', kind: null, id: 'route_search', link: 'sources', work: 'run', label: 'Route search' },
  { stage: 'extract', kind: 'needs_browser', link: 'roster?stage=extract', work: 'run', label: 'Extract' },
  { stage: 'match', kind: 'matches_to_confirm', link: 'match?state=proposed', work: 'decide', label: 'Matches to confirm' },
  { stage: 'match', kind: 'records_to_map', link: 'match?state=needs_mapping', work: 'decide', label: 'Groups to map by hand' },
  { stage: 'match', kind: 'matches_to_recheck', link: 'match?state=needs_recheck', work: 'decide', label: 'Matches to recheck' },
  { stage: 'normalise', kind: null, link: 'review', work: 'run', label: 'Drafts' },
  { stage: 'review', kind: 'drafts_to_review', link: 'review', work: 'decide', label: 'Drafts to review' },
  { stage: 'review', kind: 'decisions_out_of_date', link: 'review?show=outofdate', work: 'decide', label: 'Review decisions out of date' },
  { stage: 'review', kind: 'audit_findings', link: 'audit', work: 'decide', label: 'Audit findings' },
  { stage: 'review', kind: 'crags_to_place', link: 'crags', work: 'decide', label: 'Routes to place at a crag' },
  { stage: 'review', kind: 'crag_twins', link: 'crags', work: 'decide', label: 'Crags with twin names' },
  { stage: 'review', kind: 'same_names', link: 'crags', work: 'decide', label: 'Same names to answer' },
  { stage: 'review', kind: null, id: 'pictures', link: 'pictures', work: 'decide', label: 'Pictures to place' },
  { stage: 'publish', kind: 'routes_to_publish', link: 'review?show=ready', work: 'run', label: 'Routes to publish' },
  { stage: 'publish', kind: 'published_out_of_date', link: 'published?sort=state', work: 'decide', label: 'Published routes out of date' },
  { stage: 'publish', kind: 'published_left_behind', link: 'published?sort=state', work: 'decide', label: 'Published routes left behind' },
  { stage: 'agents', kind: 'vocabulary_to_approve', link: '#/agents/words', work: 'decide', label: 'Proposed climbing words' },
  { stage: 'agents', kind: 'test_answers_to_judge', link: '#/agents/answers', work: 'decide', label: 'Test answers to judge' },
  { stage: 'agents', kind: 'gold_to_label', link: '#/agents', work: 'fill', label: 'Pages to label for tests' },
];

// where an inbox item is decided
export const INBOX_LINK = Object.fromEntries(STEPS.filter(s => s.kind).map(s => [s.kind, s.link]));
export const stepOf = kind => STEPS.find(s => s.kind === kind) || null;
