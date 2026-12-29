const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');

const yaml = readFileSync(join(__dirname, '../workflows/pr-collab-notify.yml'), 'utf8');
const AsyncFunction = (async () => {}).constructor;
assert.match(yaml, /^  pull-requests: write$/m);
assert.match(yaml, /^  issues: write$/m);
assert.doesNotMatch(yaml, /actions\/checkout|pull_request_target/);
const reconcile = new AsyncFunction('github', 'context', yaml.split('script: |')[1]);

function fixture() {
  const head = { sha: 'abc123', ref: 'topic', repo: { id: 42 } };
  const pr = { number: 8, head, base: { ref: 'main' }, state: 'open', body: 'Refs #29', labels: [] };
  const run = { id: 2, head_sha: head.sha, head_branch: head.ref, head_repository: head.repo,
    pull_requests: [], status: 'completed', conclusion: 'success', html_url: 'https://example.org/run' };
  const runs = [run];
  const comments = [];
  const rest = {
    pulls: { get: () => ({ data: pr }), list: () => [pr] },
    actions: { listWorkflowRuns: params => {
      assert.equal(params.event, 'pull_request');
      assert.equal(params.workflow_id, 'checks.yml');
      assert.equal(params.head_sha, head.sha);
      return runs;
    } },
    issues: {
      addLabels: ({ labels }) => pr.labels.push(...labels.map(name => ({ name }))),
      removeLabel: ({ name }) => { pr.labels = pr.labels.filter(l => l.name !== name); },
      listComments: () => comments,
      createComment: ({ body }) => comments.push({ id: comments.length, user: { login: 'github-actions[bot]' }, body }),
      updateComment: ({ comment_id, body }) => { comments[comment_id].body = body; }
    }
  };
  const sync = (payload = { workflow_run: run }) =>
    reconcile({ rest, paginate: (method, params) => method(params) }, { repo: {}, payload });
  return { pr, run, runs, comments, sync, labels: () => pr.labels.map(l => l.name) };
}

test('fork fallback, failure, rerun and success update only the bot comment', async () => {
  const { run, runs, comments, sync, labels } = fixture();
  comments.push({ id: 0, user: { login: 'someone' }, body: '<!-- collab-ci-status -->' });
  run.conclusion = 'failure';
  await sync();
  assert.deepEqual(labels(), ['needs-fix']);
  assert.match(comments[1].body, /CI:NEEDS_FIX/);
  runs.unshift({ ...run, id: 1 });
  Object.assign(run, { status: 'in_progress', conclusion: null });
  await sync();
  assert.deepEqual(labels(), []);
  assert.match(comments[1].body, /CI:PENDING/);
  Object.assign(run, { status: 'completed', conclusion: 'success' });
  await sync();
  await sync();
  assert.deepEqual(labels(), ['ready-for-review']);
  assert.equal(comments.length, 2);
  assert.match(comments[1].body, /CI:READY_FOR_REVIEW/);
  assert.equal(comments[0].body, '<!-- collab-ci-status -->');
});

test('old SHA, unrelated fork and unrelated PR are ignored', async () => {
  const { run, sync, comments } = fixture();
  for (const patch of [{ head_sha: 'old' }, { head_repository: { id: 99 } }, { pull_requests: [{ number: 7 }] }]) {
    await sync({ workflow_run: { ...run, pull_requests: [{ number: 8 }], ...patch } });
  }
  assert.equal(comments.length, 0);
});

test('body edits, drafts and missing checks never inherit a green label', async () => {
  const { pr, runs, sync, labels } = fixture();
  const changed = () => sync({ inputs: { pr_number: '8' } });
  await changed();
  pr.body = 'Refs #290';
  await changed();
  assert.deepEqual(labels(), ['needs-fix']);
  pr.body = 'Refs #29\r\n\r\nSummary';
  pr.draft = true;
  await changed();
  assert.deepEqual(labels(), []);
  pr.draft = false;
  runs.length = 0;
  await changed();
  assert.deepEqual(labels(), []);
});

test('close preserves other labels, merge receipt is idempotent', async () => {
  const { pr, sync, comments, labels } = fixture();
  pr.labels = [{ name: 'bug' }, { name: 'needs-fix' }];
  pr.state = 'closed';
  await sync({ inputs: { pr_number: '8' } });
  assert.deepEqual(labels(), ['bug']);
  assert.equal(comments.length, 0);
  Object.assign(pr, { merged: true, merge_commit_sha: 'def456' });
  await sync({ inputs: { pr_number: '8' } });
  await sync({ inputs: { pr_number: '8' } });
  assert.equal(comments.length, 1);
  assert.match(comments[0].body, /MERGED.*def456/);
});

test('read-only lifecycle signal reconciles a closed fork, ignoring stale heads', async () => {
  const { run, pr, comments, sync } = fixture();
  Object.assign(pr, { state: 'closed', merged: true, merge_commit_sha: 'abcd' });
  const signal = { ...run, name: 'PR lifecycle', display_title: 'PR 8' };
  await sync({ workflow_run: { ...signal, head_sha: 'old' } });
  assert.equal(comments.length, 0);
  await sync({ workflow_run: signal });
  assert.match(comments[0].body, /MERGED.*abcd/);
  await assert.rejects(sync({ inputs: { pr_number: 'invalid' } }), /Invalid PR/);
});
