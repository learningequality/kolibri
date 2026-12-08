import { pageLoading } from 'kolibri-common/composables/usePageLoading';
import store from '../../../store';
import { showExamReport } from '../handlers';

jest.mock('kolibri/client');
jest.mock('kolibri/urls');

const EXAM_ID = 'exam-id';

describe('showExamReport', () => {
  afterEach(() => {
    store.commit('examReportViewer/RESET_STATE');
    pageLoading.value = false;
  });

  it('stops page loading when the report is already in the store', () => {
    store.commit('examReportViewer/SET_STATE', {
      exam: { id: EXAM_ID, title: 'Quiz' },
      questions: [{ exercise_id: 'exercise-id' }],
      exerciseContentNodes: [{ id: 'exercise-id' }],
    });
    pageLoading.value = true;

    showExamReport(store, {
      classId: 'class-id',
      examId: EXAM_ID,
      tryIndex: '0',
      questionNumber: '0',
      questionInteraction: '0',
    });

    expect(pageLoading.value).toBe(false);
  });
});
