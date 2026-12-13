import { computed, watch } from 'vue';
import { getReactiveRoute } from 'kolibri/router';
import { handleApiError } from 'kolibri/utils/appError';
import store from '../store';

/**
 * Provides reactive access to the current class summary and the records
 * referenced by the active route's params (`learner`, `lesson`, `quiz`,
 * `group`, `content`). Triggers `handleApiError` when `classSummary` is
 * loaded for the route's `classId` and a referenced record is missing.
 * @returns {object} Reactive class summary properties and helpers.
 */
export default function useClassSummary() {
  const route = getReactiveRoute();

  const getRecipientNamesForCourseSession = computed(() => {
    return store.getters['classSummary/getRecipientNamesForExam'];
  });

  const className = computed(() => store.state.classSummary.name);

  const isLoadedForClass = computed(() => {
    const summary = store.state.classSummary;
    const classId = route.params && route.params.classId;
    return Boolean(summary && summary.id && (!classId || summary.id === classId));
  });

  const learner = computed(() => {
    const id = route.params && route.params.learnerId;
    return id ? store.state.classSummary.learnerMap[id] || null : null;
  });

  const lesson = computed(() => {
    const id = route.params && route.params.lessonId;
    return id ? store.state.classSummary.lessonMap[id] || null : null;
  });

  const quiz = computed(() => {
    const id = route.params && route.params.quizId;
    return id ? store.state.classSummary.examMap[id] || null : null;
  });

  const group = computed(() => {
    const id = route.params && route.params.groupId;
    return id ? store.state.classSummary.groupMap[id] || null : null;
  });

  const content = computed(() => {
    const id = route.params && (route.params.resourceId || route.params.exerciseId);
    return id ? store.state.classSummary.contentMap[id] || null : null;
  });

  watch(
    [
      isLoadedForClass,
      () => route.params && route.params.learnerId,
      () => route.params && route.params.lessonId,
      () => route.params && route.params.quizId,
      () => route.params && route.params.groupId,
      () => route.params && (route.params.resourceId || route.params.exerciseId),
      learner,
      lesson,
      quiz,
      group,
      content,
    ],
    ([loaded, learnerId, lessonId, quizId, groupId, contentId]) => {
      if (!loaded) {
        return;
      }
      const missing =
        (learnerId && !learner.value) ||
        (lessonId && !lesson.value) ||
        (quizId && !quiz.value) ||
        (groupId && !group.value) ||
        (contentId && !content.value);
      if (missing) {
        handleApiError({ error: '', shouldThrow: false });
      }
    },
    { immediate: true },
  );

  return {
    className,
    getRecipientNamesForCourseSession,
    learner,
    lesson,
    quiz,
    group,
    content,
  };
}
