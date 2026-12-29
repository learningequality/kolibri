import { getExamReport } from 'kolibri-common/quizzes/utils';
import router from 'kolibri/router';
import { clearError } from 'kolibri/utils/appError';
import { pageLoading } from 'kolibri-common/composables/usePageLoading';
import samePageCheckGenerator from 'kolibri-common/utils/samePageCheckGenerator';
import { ClassesPageNames } from '../../constants';

function getExamReportFromState(state, params) {
  const {
    examReportViewer: {
      exam: { id: stateExamId } = {},
      questions = [],
      exerciseContentNodes = [],
    } = {},
  } = state;

  const { examId, questionNumber, tryIndex, questionInteraction } = params;

  if (stateExamId !== examId) {
    return null;
  }

  const exercise = exerciseContentNodes.find(
    node => node.id === questions[questionNumber].exercise_id,
  );
  if (!exercise) {
    return null;
  }

  return {
    ...state.examReportViewer,
    exercise,
    tryIndex: Number(tryIndex),
    questionNumber: Number(questionNumber),
    interactionIndex: Number(questionInteraction),
  };
}

export function showExamReport(store, params, route) {
  const { classId, examId, tryIndex, questionNumber, questionInteraction } = params;
  store.commit('SET_PAGE_NAME', ClassesPageNames.EXAM_REPORT_VIEWER);

  const examReportFromState = getExamReportFromState(store.state, params);
  if (examReportFromState) {
    store.commit('examReportViewer/SET_STATE', examReportFromState);
    clearError();
    pageLoading.value = false;
    return;
  }

  pageLoading.value = true;
  const shouldResolve = samePageCheckGenerator(route);
  const examReportPromise = getExamReport(examId, tryIndex, questionNumber, questionInteraction);
  Promise.all([examReportPromise]).then(
    ([examReport]) => {
      if (!shouldResolve()) {
        return;
      }
      store.commit('examReportViewer/SET_STATE', examReport);
      clearError();
      pageLoading.value = false;
    },
    () => {
      if (!shouldResolve()) {
        return;
      }
      pageLoading.value = false;
      router.replace({
        name: ClassesPageNames.CLASS_ASSIGNMENTS,
        params: { classId },
      });
    },
  );
}
