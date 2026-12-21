import flushPromises from 'flush-promises';
import client from 'kolibri/client';
import urls from 'kolibri/urls';
import router from 'kolibri/router';
import { UserKinds } from 'kolibri/constants';
import useUser from 'kolibri/composables/useUser';
import { handleApiError } from 'kolibri/utils/appError';
import { pageLoading } from 'kolibri-common/composables/usePageLoading';
import { showExam } from '../handlers';

jest.mock('kolibri/client');
jest.mock('kolibri/urls');
jest.mock('kolibri/utils/appError');

const exam = {
  id: 'quiz',
  data_model_version: 3,
  learners_see_fixed_order: true,
  question_sources: [
    {
      learners_see_fixed_order: true,
      questions: [{ exercise_id: 'exercise', question_id: 'question' }],
    },
  ],
};

describe('showExam', () => {
  beforeAll(() => {
    router.initRouter();
  });

  beforeEach(() => {
    urls.__echoUrls();
    useUser().setSession({
      session: { id: 'session', user_id: 'learner', kind: [UserKinds.LEARNER] },
    });
  });

  afterEach(() => {
    client.__reset();
    pageLoading.value = false;
  });

  it('clears the loader and reports the error when the content fetch fails', async () => {
    const error = new Error('Network Error');
    client.mockImplementation(({ url }) => {
      if (url.includes('learnerclassroom_detail')) {
        return Promise.resolve({ data: { id: 'classroom' } });
      }
      if (url.includes('exam_detail')) {
        return Promise.resolve({ data: exam });
      }
      return Promise.reject(error);
    });
    pageLoading.value = true;

    showExam(
      { commit: jest.fn() },
      { classId: 'classroom', examId: 'quiz', questionNumber: 0 },
      false,
      router.currentRoute,
    );
    await flushPromises();

    expect(pageLoading.value).toBe(false);
    expect(handleApiError).toHaveBeenCalledWith({ error, reloadOnReconnect: true });
  });
});
