import { del, ref } from 'vue';
import { fireEvent, render, screen } from '@testing-library/vue';
import flushPromises from 'flush-promises';
import { clearError, error } from 'kolibri/utils/appError';
import TrackProgressResource from 'kolibri-common/apiResources/TrackProgressResource';
import pending from '../../../__tests__/utils/pending';
import useContentNodeProgress from '../../../composables/useContentNodeProgress';
import useCourseContentProgress, {
  injectCourseContentProgress,
} from '../useCourseContentProgressTracking';

jest.mock('kolibri/client');
jest.mock('kolibri/urls');
jest.mock('kolibri-common/apiResources/TrackProgressResource');

const COURSE_SESSION_ID = 'course';

function resource(id) {
  return { id, content_id: `${id}-content`, channel_id: 'channel', kind: 'video' };
}

function sessionFor(id, progress) {
  return {
    session_id: `${id}-session`,
    context: { node_id: id, course_session_id: COURSE_SESSION_ID },
    progress,
  };
}

const SessionProbe = {
  setup: () => injectCourseContentProgress(),
  template: `
    <div>
      <output data-testid="session">{{ sessionReady ? progress : "loading" }}</output>
      <button data-testid="add-progress" @click="handleAddProgress(0.3)"></button>
      <button data-testid="restart" @click="restartContentSession"></button>
    </div>
  `,
};

function renderSession({ contentNode = ref(null), activeTest = ref(null) }) {
  return render({
    components: { SessionProbe },
    setup() {
      useCourseContentProgress({
        contentNode,
        courseSessionId: ref(COURSE_SESSION_ID),
        activeTest,
      });
    },
    template: '<SessionProbe />',
  });
}

describe('useCourseContentProgress', () => {
  const { contentNodeProgressMap } = useContentNodeProgress();

  afterEach(() => {
    clearError();
    Object.keys(contentNodeProgressMap).forEach(id => del(contentNodeProgressMap, id));
    jest.resetAllMocks();
  });

  it('ignores a session failure after the page is left', async () => {
    const session = pending();
    TrackProgressResource.create.mockReturnValue(session.promise);
    const { unmount } = renderSession({ activeTest: ref({ unitId: 'unit', testType: 'pre' }) });
    await flushPromises();
    expect(TrackProgressResource.create).toHaveBeenCalledTimes(1);
    unmount();
    session.reject({ response: { status: 500 } });
    await flushPromises();
    expect(error.value).toBeNull();
  });

  describe('when the learner moves to another resource before the session starts', () => {
    let first;
    let second;

    beforeEach(async () => {
      first = pending();
      second = pending();
      TrackProgressResource.create
        .mockReturnValueOnce(first.promise)
        .mockReturnValueOnce(second.promise);
      const contentNode = ref(resource('first'));
      renderSession({ contentNode });
      await flushPromises();
      contentNode.value = resource('second');
      await flushPromises();
      expect(TrackProgressResource.create).toHaveBeenCalledTimes(2);
    });

    it('ignores a late failure of the first session', async () => {
      second.resolve(sessionFor('second', 0.25));
      await flushPromises();
      first.reject({ response: { status: 500 } });
      await flushPromises();
      expect(error.value).toBeNull();
      expect(screen.getByTestId('session')).toHaveTextContent('0.25');
    });

    it('keeps loading when the first session starts before the second', async () => {
      first.resolve(sessionFor('first', 1));
      await flushPromises();
      expect(screen.getByTestId('session')).toHaveTextContent('loading');
      second.resolve(sessionFor('second', 0.25));
      await flushPromises();
      expect(screen.getByTestId('session')).toHaveTextContent('0.25');
    });

    it('keeps the second session when the first starts last', async () => {
      second.resolve(sessionFor('second', 0.25));
      await flushPromises();
      first.resolve(sessionFor('first', 1));
      await flushPromises();
      expect(screen.getByTestId('session')).toHaveTextContent('0.25');
    });
  });

  it('records progress reported by a closing viewer under its own resource', async () => {
    const left = resource('left');
    const opened = resource('opened');
    const openedSession = pending();
    TrackProgressResource.create
      .mockResolvedValueOnce(sessionFor(left.id, 0.5))
      .mockReturnValueOnce(openedSession.promise);
    TrackProgressResource.updateSession.mockResolvedValue({});
    const contentNode = ref(left);
    renderSession({ contentNode });
    await flushPromises();
    expect(contentNodeProgressMap[left.content_id]).toBe(0.5);
    contentNode.value = opened;
    await flushPromises();
    await fireEvent.click(screen.getByTestId('add-progress'));
    openedSession.resolve(sessionFor(opened.id, 0));
    await flushPromises();
    expect(screen.getByTestId('session')).toHaveTextContent(/^0$/);
    expect(contentNodeProgressMap[left.content_id]).toBe(0.8);
    expect(contentNodeProgressMap[opened.content_id]).toBe(0);
  });

  it.each([
    ['resource', { contentNode: resource('first') }],
    ['test', { activeTest: { unitId: 'unit', testType: 'pre' } }],
  ])('ignores a session failure once its %s is no longer shown', async (_, shown) => {
    const session = pending();
    TrackProgressResource.create.mockReturnValue(session.promise);
    const contentNode = ref(shown.contentNode);
    const activeTest = ref(shown.activeTest);
    renderSession({ contentNode, activeTest });
    await flushPromises();
    expect(TrackProgressResource.create).toHaveBeenCalledTimes(1);
    contentNode.value = undefined;
    activeTest.value = null;
    await flushPromises();
    session.reject({ response: { status: 500 } });
    await flushPromises();
    expect(error.value).toBeNull();
  });

  describe('when the learner restarts a resource', () => {
    let save;
    let contentNode;
    let unmount;

    beforeEach(async () => {
      save = pending();
      TrackProgressResource.create.mockImplementation(({ node_id }) =>
        Promise.resolve(sessionFor(node_id, 0)),
      );
      TrackProgressResource.updateSession.mockReturnValue(save.promise);
      contentNode = ref(resource('first'));
      ({ unmount } = renderSession({ contentNode }));
      await flushPromises();
      await fireEvent.click(screen.getByTestId('add-progress'));
      await fireEvent.click(screen.getByTestId('restart'));
      await flushPromises();
      expect(TrackProgressResource.updateSession).toHaveBeenCalledTimes(1);
      TrackProgressResource.create.mockClear();
    });

    it('starts a repeat session once the progress is saved', async () => {
      save.resolve({});
      await flushPromises();
      expect(TrackProgressResource.create).toHaveBeenCalledTimes(1);
      expect(TrackProgressResource.create).toHaveBeenCalledWith(
        expect.objectContaining({ node_id: 'first', repeat: true }),
      );
    });

    it('starts no session when the page is left before the progress is saved', async () => {
      unmount();
      save.resolve({});
      await flushPromises();
      expect(TrackProgressResource.create).not.toHaveBeenCalled();
    });

    it('does not repeat the next resource when it is opened before the progress is saved', async () => {
      contentNode.value = resource('second');
      await flushPromises();
      save.resolve({});
      await flushPromises();
      expect(TrackProgressResource.create).toHaveBeenCalledTimes(1);
      expect(TrackProgressResource.create).toHaveBeenCalledWith(
        expect.not.objectContaining({ repeat: true }),
      );
    });
  });

  it('keeps a started session when the learner returns before the other one starts', async () => {
    const second = pending();
    TrackProgressResource.create
      .mockResolvedValueOnce(sessionFor('first', 0.5))
      .mockReturnValueOnce(second.promise);
    const contentNode = ref(resource('first'));
    renderSession({ contentNode });
    await flushPromises();
    contentNode.value = resource('second');
    await flushPromises();
    contentNode.value = resource('first');
    await flushPromises();
    second.resolve(sessionFor('second', 0.25));
    await flushPromises();
    expect(TrackProgressResource.create).toHaveBeenCalledTimes(2);
    expect(screen.getByTestId('session')).toHaveTextContent('0.5');
  });
});
