import useFacilities from 'kolibri-common/composables/useFacilities';
import { pageLoading } from 'kolibri-common/composables/usePageLoading';

export function classIdParamRequiredGuard(toRoute, subtopicName, next) {
  if (!toRoute.params.classId) {
    const { userIsMultiFacilityAdmin } = useFacilities();
    const redirectPage = userIsMultiFacilityAdmin.value
      ? 'AllFacilitiesPage'
      : 'CoachClassListPage';

    next({
      name: redirectPage,
      params: { subtopicName },
    });
    pageLoading.value = false;
    return true;
  }
}

/** Matches a compact (no-dash) UUID: exactly 32 lowercase hex characters. */
export const COMPACT_UUID_PATTERN = '[0-9a-f]{32}';

export const RouteSegments = {
  OPTIONAL_CLASS: `/:classId(${COMPACT_UUID_PATTERN})?`,
  CLASS: `/:classId(${COMPACT_UUID_PATTERN})`,
  LESSON: `/lessons/:lessonId(${COMPACT_UUID_PATTERN})`,
  ALL_LESSONS: '/lessons',
  PREVIEW: `/preview/:contentId(${COMPACT_UUID_PATTERN})`,
  RESOURCE: `/resources/:resourceId(${COMPACT_UUID_PATTERN})`,
  ALL_LEARNERS: '/learners',
  LEARNER: `/learners/:learnerId(${COMPACT_UUID_PATTERN})`,
  OPTIONAL_LEARNER: `/learners/:learnerId(${COMPACT_UUID_PATTERN})?`,
  EXERCISE: `/exercises/:exerciseId(${COMPACT_UUID_PATTERN})`,
  QUESTIONS: '/questions',
  QUESTION: '/questions/:questionId',
  TRY: '/try/:tryIndex',
  INTERACTION: '/interactions/:interactionIndex',
  OPTIONAL_GROUP: `/groups/:groupId(${COMPACT_UUID_PATTERN})?`,
  ALL_GROUPS: '/groups',
  GROUP: `/groups/:groupId(${COMPACT_UUID_PATTERN})`,
  QUIZ: `/quizzes/:quizId(${COMPACT_UUID_PATTERN})`,
  ALL_QUIZZES: '/quizzes',
  ALL_COURSES: '/courses',
  COURSE_SESSION: `/courses/:courseSessionId(${COMPACT_UUID_PATTERN})`,
};
