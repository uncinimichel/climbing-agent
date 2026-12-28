// How an inbox item is named on screen: a title for the home list, a short label for the
// rail, the unit of its count, and the longer explanation shown when a row is opened.

const GOLD_Q = { facts: ['page to check for descent, approach and protection', 'pages to check for descent, approach and protection'], pages: ['page with several routes', 'pages with several routes'], grades: ['grade to list', 'grades to list'], prose: ['prose page', 'prose pages'] };

export function decisionTitle(i) {
  const t = {
    leads_to_approve: `Approve ${i.count} leads`, permission_to_record: `Record permission for ${i.count} ask-first sites`,
    books_to_buy: `${i.count} guidebook${i.count === 1 ? "" : "s"} to buy`,
    search_budget: `Confirm the search budget`, matches_to_confirm: `Confirm ${i.count} proposed matches`,
    records_to_map: `Map ${i.count} groups by hand`, matches_to_recheck: `Recheck ${i.count} confirmed match${i.count === 1 ? '' : 'es'} whose page changed`,
    audit_findings: `Look at ${i.count} audit finding${i.count === 1 ? '' : 's'}: ${Object.entries(i.verdicts || {}).map(([v, n]) => `${n} ${v.replace(/_/g, ' ')}`).join(', ')}`, drafts_to_review: `Review ${i.count} drafts`,
    routes_to_publish: `Publish ${i.count} routes`,
    crags_to_place: `Place ${i.count} route${i.count === 1 ? '' : 's'} at a crag`, crag_twins: `Say whether ${i.count} pair${i.count === 1 ? ' is' : 's are'} one crag`,
    same_names: `Answer ${i.count} same-name question${i.count === 1 ? '' : 's'}`,
    decisions_out_of_date: `Look again at ${i.count} draft${i.count === 1 ? '' : 's'} with review decisions out of date`,
    published_out_of_date: `${i.count} published route${i.count === 1 ? '' : 's'} out of date: look again and publish`,
    published_left_behind: `${i.count} published route${i.count === 1 ? '' : 's'} left behind: the draft moved or is gone`,
    label_request: i.title,
    vocabulary_to_approve: `Decide on ${i.count} proposed climbing word${i.count === 1 ? '' : 's'}`,
    test_answers_to_judge: `Judge ${i.count} test answer${i.count === 1 ? '' : 's'} of the agents`,
    gold_to_label: `Label ${i.count} page${i.count === 1 ? '' : 's'} so the agents can be tested`,
    needs_browser: `${i.count} page${i.count === 1 ? ' needs' : 's need'} a browser`,
  }[i.kind];
  return t || i.title;
}

// a label short enough for one line of the rail; the count stands beside it
export function shortTitle(i) {
  return {
    leads_to_approve: 'Leads to approve', permission_to_record: 'Permissions to record', books_to_buy: 'Guidebooks to buy',
    sites_by_hand: 'Sites to read yourself', names_to_decide: 'Other names to decide', same_name_routes: 'Same name: one route or two?', search_budget: 'Search budget',
    matches_to_confirm: 'Matches to confirm', records_to_map: 'Groups to map by hand', matches_to_recheck: 'Matches to recheck',
    audit_findings: 'Audit findings', drafts_to_review: 'Drafts to review', routes_to_publish: 'Routes to publish',
    crags_to_place: 'Routes to place at a crag', crag_twins: 'Crags with twin names', same_names: 'Same names to answer',
    decisions_out_of_date: 'Review decisions out of date', published_out_of_date: 'Published routes out of date',
    published_left_behind: 'Published routes left behind',
    needs_browser: 'Pages that need a browser', vocabulary_to_approve: 'Proposed climbing words',
    test_answers_to_judge: 'Test answers to judge', gold_to_label: 'Pages to label for tests',
  }[i.kind] || i.title;
}

export function unit(i) {
  return { gold_to_label: 'cards', vocabulary_to_approve: 'words', test_answers_to_judge: 'answers', needs_browser: 'pages', label_request: 'site', audit_findings: 'findings', matches_to_recheck: 'groups', search_budget: 'searches', drafts_to_review: 'drafts', routes_to_publish: 'routes', crags_to_place: 'routes', crag_twins: 'pairs', same_names: 'routes', decisions_out_of_date: 'drafts', published_out_of_date: 'routes', published_left_behind: 'routes', matches_to_confirm: 'groups', records_to_map: 'groups', books_to_buy: 'books' }[i.kind] || 'items';
}

// what deciding it unblocks, in a sentence or two
export function explain(i) {
  return i.kind === 'label_request' ? `Asks only, blocks nothing. Gives ${i.unblocks}. Run ${i.command}`
    : i.kind === 'vocabulary_to_approve' ? 'Blocks nothing in this research. An agent has looked each word up; you accept it, reject it or ask for more on the Agents screen.'
      : i.kind === 'test_answers_to_judge' ? 'Blocks nothing in this research. Each is an answer of an agent where the gold is silent or differs; until you judge it on the Agents screen it counts against that agent.'
        : i.kind === 'gold_to_label' ? `Blocks nothing in this research. Pages to label so the agents have known answers to be tested on: ${Object.entries(i.queues || {}).filter(([, n]) => n).map(([q, n]) => `${n} ${(GOLD_Q[q] || [q, q])[n === 1 ? 0 : 1]}`).join(', ')}. On the Agents screen.`
          : i.kind === 'needs_browser' ? 'Blocks nothing. Their text is not trusted, so Extract skips them; a later deployment can fetch them with a headless browser.'
            : i.unblocks;
}
