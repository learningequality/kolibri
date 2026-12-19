import pluginData from 'kolibri-plugin-data';
import flushPromises from 'flush-promises';
import mock from 'xhr-mock';
import heartbeat from 'kolibri/heartbeat';
import router from 'kolibri/router';
import { UserKinds } from 'kolibri/constants';
import { clearError, error } from 'kolibri/utils/appError';
import { pageLoading } from 'kolibri-common/composables/usePageLoading';
import { showExam } from '../handlers';

describe('showExam', () => {
  const store = { commit: jest.fn() };
  let contentRequest;
  let contentRequested;
  let examRequest;
  let examRequested;
  let holdExamRequest;
  let exerciseId;
  let sessionRequest;
  let holdSessionRequest;
  let unexpectedXhrErrors;
  const networkError = new Error('Network failure');
  const session = { id: 'session', user_id: 'learner', kind: [UserKinds.LEARNER] };

  beforeAll(() => {
    router.initRouter({ mode: 'abstract' });
    const warn = jest.spyOn(console, 'warn').mockImplementation(() => {});
    try {
      router.initRoutes([
        {
          name: 'QUIZ',
          path: '/quiz/:classId/:examId/:questionNumber',
          handler: toRoute => showExam(store, toRoute.params, false, toRoute),
        },
      ]);
    } finally {
      warn.mockRestore();
    }
  });

  beforeEach(async () => {
    pluginData.urls = {
      urls: {
        'kolibri:kolibri.plugins.learn:learnerclassroom_detail': [
          ['api/classroom/%(id)s/', ['id']],
        ],
        'kolibri:core:exam_detail': [['api/exam/%(id)s/', ['id']]],
        'kolibri:core:contentnode_list': [['api/content/contentnode/', []]],
        'kolibri:core:session_detail': [['api/session/%(id)s/', ['id']]],
      },
    };
    store.commit.mockClear();
    holdSessionRequest = false;
    holdExamRequest = false;
    examRequest = null;
    contentRequest = null;
    exerciseId = 'exercise';
    sessionRequest = null;
    if (router.currentRoute.path !== '/') {
      await router.push('/');
    }
    jest.spyOn(console, 'groupCollapsed').mockImplementation(() => {});
    jest.spyOn(console, 'log').mockImplementation(() => {});
    jest.spyOn(console, 'trace').mockImplementation(() => {});
    unexpectedXhrErrors = [];
    mock.setup();
    mock.error(({ err }) => {
      if (err !== networkError) {
        unexpectedXhrErrors.push(err);
      }
    });
    mock.use((req, res) => {
      const path = req.url().path;
      if (path === '/api/content/contentnode/') {
        return holdResponse(res, request => {
          contentRequest = request;
          contentRequested();
        });
      }
      if (path === '/api/exam/quiz/' && holdExamRequest) {
        return holdResponse(res, request => {
          examRequest = request;
          examRequested();
        });
      }
      if (path === '/api/session/current/' && holdSessionRequest) {
        return holdResponse(res, request => (sessionRequest = request));
      }
      const responses = {
        '/api/session/current/': session,
        '/api/classroom/classroom/': { id: 'classroom' },
        '/api/exam/quiz/': {
          id: 'quiz',
          data_model_version: 3,
          learners_see_fixed_order: true,
          question_sources: [
            {
              learners_see_fixed_order: true,
              questions: [{ exercise_id: exerciseId, question_id: 'question' }],
            },
          ],
        },
      };
      return responses[path] && res.status(200).body(JSON.stringify(responses[path]));
    });
    await heartbeat.startPolling();
  });

  afterEach(async () => {
    if (holdSessionRequest && sessionRequest) {
      await sessionRequest.fail();
    }
    heartbeat.setReloadOnReconnect(false);
    holdSessionRequest = false;
    await heartbeat.pollSessionEndPoint();
    heartbeat.stopPolling();
    clearError();
    pageLoading.value = false;
    delete pluginData.urls;
    mock.teardown();
    jest.restoreAllMocks();
    expect(unexpectedXhrErrors).toEqual([]);
  });

  async function responseDelivered() {
    await flushPromises();
    // axios's XHR adapter defers onloadend to a setTimeout on an XHR without an onloadend
    // property, and xhr-mock's has none.
    await flushPromises();
  }

  function holdResponse(res, hold) {
    return new Promise((resolve, reject) => {
      hold({
        respond: (status, data) => {
          resolve(res.status(status).body(JSON.stringify(data)));
          return responseDelivered();
        },
        fail: () => {
          reject(networkError);
          return responseDelivered();
        },
      });
    });
  }

  async function openQuiz() {
    const requested = new Promise(resolve => (contentRequested = resolve));
    await router.push('/quiz/classroom/quiz/0');
    await requested;
    expect(pageLoading.value).toBe(true);
  }

  it('reports an HTTP 500 response', async () => {
    await openQuiz();
    await contentRequest.respond(500, { detail: 'Quiz content failed' });

    expect(pageLoading.value).toBe(false);
    expect(JSON.parse(error.value)).toMatchObject({ status: 500 });
  });

  it('preserves the destination loader and avoids reloading on reconnect', async () => {
    const consoleError = jest.spyOn(console, 'error').mockImplementation(() => {});
    await openQuiz();
    await router.push('/home');
    pageLoading.value = true;
    await contentRequest.fail();

    expect(pageLoading.value).toBe(true);
    expect(error.value).toBeNull();

    heartbeat.monitorDisconnect();
    await heartbeat.pollSessionEndPoint();

    expect(consoleError).not.toHaveBeenCalled();
  });

  it('preserves the destination loader when the quiz fetch fails after navigating away', async () => {
    holdExamRequest = true;
    const requested = new Promise(resolve => (examRequested = resolve));
    await router.push('/quiz/classroom/quiz/0');
    await requested;
    await router.push('/home');
    pageLoading.value = true;
    await examRequest.respond(500, { detail: 'Quiz failed' });

    expect(pageLoading.value).toBe(true);
    expect(error.value).toBeNull();
  });

  it('ignores a content failure from an earlier visit to the same quiz URL', async () => {
    await openQuiz();
    const oldRequest = contentRequest;
    await router.push('/home');
    exerciseId = 'replacement-exercise';
    await openQuiz();
    expect(contentRequest).not.toBe(oldRequest);

    await oldRequest.respond(500, { detail: 'Old quiz request failed' });

    expect(pageLoading.value).toBe(true);
    expect(error.value).toBeNull();

    await contentRequest.respond(200, [{ id: exerciseId }]);

    expect(pageLoading.value).toBe(false);
    expect(error.value).toBeNull();
    expect(store.commit).toHaveBeenCalledWith(
      'examViewer/SET_STATE',
      expect.objectContaining({ contentNodeMap: { [exerciseId]: { id: exerciseId } } }),
    );
  });

  it('clears the loader on a network failure and reloads on reconnect', async () => {
    const consoleError = jest.spyOn(console, 'error').mockImplementation(() => {});
    await openQuiz();
    holdSessionRequest = true;
    await contentRequest.fail();
    await sessionRequest.fail();
    sessionRequest = null;

    expect(pageLoading.value).toBe(false);
    expect(error.value).toBeNull();
    holdSessionRequest = false;
    await heartbeat.pollSessionEndPoint();

    expect(consoleError).toHaveBeenCalledTimes(1);
    expect(consoleError.mock.calls[0][0].message).toMatch(/Not implemented: navigation/);
  });
});
