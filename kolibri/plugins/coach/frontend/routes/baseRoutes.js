import { PageNames } from '../constants';
import { RouteSegments } from './utils';

const { OPTIONAL_CLASS } = RouteSegments;

export default {
  classHome: {
    name: PageNames.HOME_PAGE,
    path: OPTIONAL_CLASS + '/home',
  },
  courses: {
    name: PageNames.COURSES_ROOT,
    path: OPTIONAL_CLASS + '/courses',
  },
  lessons: {
    name: PageNames.LESSONS_ROOT,
    path: OPTIONAL_CLASS + '/lessons',
  },
  quizzes: {
    name: PageNames.EXAMS_ROOT,
    path: OPTIONAL_CLASS + '/quizzes',
  },
  learners: {
    name: PageNames.LEARNERS_ROOT,
    path: OPTIONAL_CLASS + '/learners',
  },
  groups: {
    name: PageNames.GROUPS_ROOT,
    path: OPTIONAL_CLASS + '/groups',
  },
};
