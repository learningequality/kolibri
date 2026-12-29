import isEqual from 'lodash/isEqual';
import omit from 'lodash/omit';
import { clearError } from 'kolibri/utils/appError';

function isSamePage(to, from) {
  return (
    to.path === from.path &&
    isEqual(omit(to.query, 'base_languages'), omit(from.query, 'base_languages'))
  );
}

export default function clearErrorOnNavigation(to, from, next) {
  if (!isSamePage(to, from)) {
    clearError();
  }
  next();
}
