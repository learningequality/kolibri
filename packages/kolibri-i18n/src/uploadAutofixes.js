const logging = require('kolibri-logging');

const PAGE_LIMIT = 500;

module.exports = async function uploadAutofixes(fixes, { projectId, branch, token }) {
  async function request(resource, { query = {}, body } = {}) {
    const url = new URL(`https://api.crowdin.com/api/v2/projects/${projectId}/${resource}`);
    url.search = new URLSearchParams(query);
    const response = await fetch(url, {
      method: body ? 'POST' : 'GET',
      headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
      body: body && JSON.stringify(body),
    });
    if (!response.ok) {
      const reason = await response.text();
      throw new Error(`Crowdin returned ${response.status}: ${reason}`);
    }
    return (await response.json()).data;
  }

  async function list(resource, query) {
    const items = await request(resource, { query: { ...query, limit: PAGE_LIMIT } });
    return items.map(({ data }) => data);
  }

  async function approveFix(stringId, { crowdinCode: languageId, translation: broken, fix: text }) {
    const suggestions = await list('translations', { stringId, languageId });
    const approvals = await list('approvals', { stringId, languageId });
    const approvedTexts = approvals.map(
      ({ translationId }) => suggestions.find(({ id }) => id === translationId)?.text,
    );
    if (approvedTexts.includes(text)) {
      return;
    }
    if (approvedTexts.some(approvedText => approvedText !== broken)) {
      throw new Error('Crowdin has a different approved translation since the download');
    }
    // Crowdin refuses to add a translation that a string already has as a suggestion.
    const translation =
      suggestions.find(suggestion => suggestion.text === text) ||
      (await request('translations', { body: { stringId, languageId, text } }));
    await request('approvals', { body: { translationId: translation.id } });
  }

  const branches = await list('branches', { name: branch });
  const branchId = branches.find(({ name }) => name === branch)?.id;
  if (!branchId) {
    throw new Error(`Crowdin has no branch named ${branch}`);
  }

  const errors = [];
  for (const fix of fixes) {
    try {
      const matches = await list('strings', { branchId, filter: fix.id, scope: 'identifier' });
      const strings = matches.filter(({ identifier }) => identifier === fix.id);
      if (!strings.length) {
        throw new Error('Crowdin has no such message');
      }
      for (const { id } of strings) {
        await approveFix(id, fix);
      }
      logging.info(`Uploaded ${fix.crowdinCode} ${fix.id}`);
    } catch (error) {
      errors.push(`${fix.crowdinCode} ${fix.id}: ${error.message}`);
    }
  }
  if (errors.length) {
    throw new Error(`Could not upload ${errors.length} of ${fixes.length}:\n${errors.join('\n')}`);
  }
};
