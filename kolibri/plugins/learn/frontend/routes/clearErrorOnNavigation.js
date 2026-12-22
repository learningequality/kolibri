import { clearError } from 'kolibri/utils/appError';

export default function clearErrorOnNavigation(to, from, next) {
  if (to.path !== from.path) {
    clearError();
  }
  next();
}
