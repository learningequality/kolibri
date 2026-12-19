import { render } from '@testing-library/vue';
import pluginData from 'kolibri-plugin-data';
import mock from 'xhr-mock';
import { UserKinds } from 'kolibri/constants';
import useUser from 'kolibri/composables/useUser';
import useProgressTracking from '../useProgressTracking';

describe('quiz progress tracking', () => {
  let methods;
  let respondToPost;

  beforeEach(() => {
    jest.useFakeTimers();
    pluginData.urls = {
      urls: {
        'kolibri:core:trackprogress_list': [['api/trackprogress/', []]],
        'kolibri:core:trackprogress_detail': [['api/trackprogress/%(id)s/', ['id']]],
      },
    };
    useUser().setSession({
      session: { id: 'session', user_id: 'learner', kind: [UserKinds.LEARNER] },
    });
    methods = [];
    mock.setup();
    mock.use((req, res) => {
      methods.push(req.method());
      if (req.method() === 'POST') {
        const body = { session_id: 'session', time_spent: 0, progress: 0, complete: false };
        return new Promise(resolve => {
          respondToPost = () => resolve(res.status(200).body(JSON.stringify(body)));
        });
      }
      return res.status(200).body(JSON.stringify({ session_id: 'session' }));
    });
  });

  afterEach(() => {
    mock.teardown();
    jest.useRealTimers();
    delete pluginData.urls;
  });

  async function startTracking({ unmountBeforeSessionStarts }) {
    let started;
    const { unmount } = render({
      setup() {
        const tracking = useProgressTracking();
        started = tracking
          .initContentSession({ quizId: 'quiz' })
          .then(tracking.startTrackingProgress);
        return () => null;
      },
    });
    await jest.advanceTimersByTimeAsync(0);
    if (unmountBeforeSessionStarts) {
      unmount();
    }
    respondToPost();
    // axios's XHR adapter defers onloadend to a setTimeout on an XHR without an onloadend
    // property, and xhr-mock's has none.
    await jest.advanceTimersByTimeAsync(0);
    await started;
    await jest.advanceTimersByTimeAsync(120001);
    return unmount;
  }

  it('sends progress after session initialization finishes while mounted', async () => {
    const unmount = await startTracking({ unmountBeforeSessionStarts: false });

    expect(methods).toEqual(['POST', 'PUT']);
    unmount();
    await jest.advanceTimersByTimeAsync(1);
  });

  it('does not start tracking when session initialization finishes after unmount', async () => {
    await startTracking({ unmountBeforeSessionStarts: true });

    expect(methods).toEqual(['POST']);
    expect(jest.getTimerCount()).toBe(0);
  });
});
