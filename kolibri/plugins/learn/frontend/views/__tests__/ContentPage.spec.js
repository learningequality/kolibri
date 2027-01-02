import { render, waitFor } from '@testing-library/vue';
import VueRouter from 'vue-router';
import client from 'kolibri/client';
import makeStore from '../../__tests__/utils/makeStore';
import ContentPage from '../ContentPage';

jest.mock('kolibri/urls');
jest.mock('kolibri/client');

const LESSON_ID = 'lesson-id';

const content = {
  id: 'node-id',
  content_id: 'content-id',
  channel_id: 'channel-id',
  kind: 'video',
  title: 'Resource',
  ancestors: [],
};

describe('ContentPage', () => {
  it('starts a session without the lesson when the learner is not assigned to it', async () => {
    client.__setPayload({ session_id: 'session-id', progress: 0, context: {} });
    client.mockRejectedValueOnce({
      response: {
        status: 400,
        data: [{ id: 'INVALID', metadata: { field: 'lesson_id', message: 'Invalid lesson_id' } }],
      },
    });
    const router = new VueRouter();
    router.replace({ query: { lessonId: LESSON_ID } });

    render(ContentPage, {
      props: { content, lessonId: LESSON_ID },
      store: makeStore(),
      routes: router,
    });

    await waitFor(() => {
      const starts = client.mock.calls.map(([{ data }]) => data).filter(data => data?.node_id);
      expect(starts.map(data => data.lesson_id)).toEqual([LESSON_ID, undefined]);
    });
    await waitFor(() => expect(router.currentRoute.query).toEqual({}));
  });
});
