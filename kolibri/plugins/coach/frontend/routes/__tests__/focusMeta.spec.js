import coursesRoutes from '../coursesRoutes';
import examRoutes from '../examRoutes';
import groupsRoutes from '../groupsRoutes';
import lessonsRoutes from '../lessonsRoutes';
import { PageNames } from '../../constants';

const routes = [...coursesRoutes, ...examRoutes, ...groupsRoutes, ...lessonsRoutes];

function matchedRecords(records, name, ancestors = []) {
  for (const record of records) {
    const matched = [...ancestors, record];
    if (record.name === name) {
      return matched;
    }
    const found = record.children && matchedRecords(record.children, name, matched);
    if (found) {
      return found;
    }
  }
  return null;
}

function setsFlag(name, flag) {
  return matchedRecords(routes, name).some(record => record.meta?.[flag]);
}

describe('coach route focus flags', () => {
  it.each([
    PageNames.COURSE_SUMMARY_LEARNER,
    PageNames.COURSE_SUMMARY_OBJECTIVE,
    PageNames.COURSE_SUMMARY_ASSIGN,
    PageNames.COURSES_ASSIGN,
    PageNames.QUIZ_SECTION_SIDE_PANEL,
    PageNames.QUIZ_SELECT_RESOURCES,
    PageNames.LESSON_SELECT_RESOURCES,
  ])('marks %s as a panel', name => {
    expect(setsFlag(name, 'panel')).toBe(true);
  });

  it.each([
    PageNames.COURSE_SUMMARY_UNITS,
    PageNames.COURSE_SUMMARY_LEARNERS,
    PageNames.COURSE_SUMMARY_OBJECTIVES,
    PageNames.UNIT_DETAIL_LESSONS,
    PageNames.UNIT_DETAIL_OBJECTIVES,
    PageNames.EXAM_CREATION_ROOT,
    PageNames.EXAM_SUMMARY,
    PageNames.QUIZ_LEARNER_REPORT,
    PageNames.QUIZ_QUESTION_REPORT,
    PageNames.GROUP_LESSON_SUMMARY,
    PageNames.GROUP_EXAM_SUMMARY,
    PageNames.LESSON_SUMMARY,
    PageNames.LESSON_EXERCISE_LEARNER_REPORT,
    PageNames.LESSON_LEARNER_EXERCISE_REPORT,
    PageNames.LESSON_EXERCISE_QUESTION_REPORT,
  ])('marks %s to keep focus', name => {
    expect(setsFlag(name, 'keepFocus')).toBe(true);
  });
});
