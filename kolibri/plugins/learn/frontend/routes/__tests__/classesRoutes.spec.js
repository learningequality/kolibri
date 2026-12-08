import routes from '../classesRoutes';
import { ClassesPageNames } from '../../constants';

describe('learn class route focus flags', () => {
  it.each([ClassesPageNames.EXAM_VIEWER, ClassesPageNames.EXAM_REPORT_VIEWER])(
    'marks %s to keep focus',
    name => {
      expect(routes.find(route => route.name === name).meta.keepFocus).toBe(true);
    },
  );
});
