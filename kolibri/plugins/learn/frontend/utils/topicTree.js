import ContentNodeResource from 'kolibri-common/apiResources/ContentNodeResource';

export async function fetchChildAndNextSiblings(tree, childId) {
  const { results = [], more = null } = tree.children || {};
  const index = results.findIndex(child => child.id === childId);
  if (index === -1) {
    return more
      ? fetchChildAndNextSiblings(await ContentNodeResource.fetchTree(more), childId)
      : [];
  }
  const children = results.slice(index);
  if (children.length > 1 || !more) {
    return children;
  }
  const nextPage = await ContentNodeResource.fetchTree(more);
  return [...children, ...(nextPage.children?.results || [])];
}
