import { PageNames } from '../constants';
import { getSidePanelRoutes } from '../utils';

const SIDE_PANELS = [
  PageNames.FILTER_USERS_SIDE_PANEL,
  PageNames.ASSIGN_COACHES_SIDE_PANEL,
  PageNames.REMOVE_FROM_CLASSES_SIDE_PANEL,
  PageNames.ENROLL_LEARNERS_SIDE_PANEL,
  PageNames.ADD_NEW_USER_SIDE_PANEL,
];

describe('getSidePanelRoutes', () => {
  it.each(['', 'TRASH'])('marks every side panel route as a panel (suffix %p)', suffix => {
    const routes = getSidePanelRoutes(SIDE_PANELS, suffix);
    expect(routes).toHaveLength(SIDE_PANELS.length);
    for (const route of routes) {
      expect(route.meta.panel).toBe(true);
    }
  });
});
