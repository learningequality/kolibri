import { fireEvent, render, screen, waitFor, within } from '@testing-library/vue';
import flushPromises from 'flush-promises';
import client from 'kolibri/client';
import urls from 'kolibri/urls';
import Modalities from 'kolibri-constants/Modalities';
import ContentNodeResource from 'kolibri-common/apiResources/ContentNodeResource';
import makeStore from '../../__tests__/utils/makeStore';
import ContentPage from '../ContentPage';
import QuizRenderer from '../QuizRenderer';
import AssessmentWrapper from '../AssessmentWrapper';
import { learnStrings } from '../commonLearnStrings';

jest.mock('kolibri/client');
jest.mock('kolibri/urls');
jest.mock('kolibri/composables/useUser');
jest.mock('kolibri/composables/useTotalProgress');
jest.mock('kolibri-common/apiResources/ContentNodeResource');
jest.mock('../../composables/useContentLink');
jest.mock('../../composables/useDeviceSettings');
jest.mock('../../composables/useLearnerResources');
jest.mock('../../composables/currentDeviceData');

const ANSWER = 'Answer';
const BREAK = 'Break';
const RESOURCE_COMPLETED = learnStrings.resourceCompletedLabel$();

const ContentViewerStub = {
  name: 'ContentViewer',
  props: ['itemId'],
  methods: {
    checkAnswer() {
      return { correct: 1, answerState: { response: this.itemId } };
    },
  },
  template: `
    <div>
      <button @click="$emit('interaction')">${ANSWER}</button>
      <button @click="$emit('error', 'renderer error')">${BREAK}</button>
    </div>
  `,
};

function makeContent(options) {
  return {
    id: 'node-id',
    content_id: 'content-id',
    channel_id: 'channel-id',
    parent: 'root',
    kind: 'exercise',
    title: 'Assessment',
    ancestors: [],
    files: [],
    options,
    assessmentmetadata: {
      assessment_item_ids: ['item-1', 'item-2'],
      randomize: false,
      mastery_model: { type: 'm_of_n', m: 2, n: 2 },
    },
  };
}

let sessionComplete;

function sessionUpdates() {
  return client.mock.calls
    .map(([request]) => request)
    .filter(({ method, url }) => method === 'PUT' && url.includes('trackprogress'));
}

function savedInteractions() {
  return sessionUpdates().flatMap(({ data }) => data.interactions || []);
}

function renderPage(content) {
  return render(ContentPage, {
    props: { content },
    store: makeStore(),
    routes: [],
    // eslint-disable-next-line kolibri/tests-no-stubs
    stubs: { ContentViewer: ContentViewerStub },
  });
}

describe('ContentPage after a renderer error', () => {
  beforeEach(() => {
    client.mockReset();
    urls.__echoUrls();
    sessionComplete = false;
    const currentTry = { attemptlogs: [], complete: true, end_timestamp: new Date() };
    client.mockImplementation(({ url, method }) => {
      if (url.includes('trackprogress')) {
        if (method === 'PUT') {
          return Promise.resolve({ data: { complete: sessionComplete } });
        }
        return Promise.resolve({
          data: {
            session_id: 'session-id',
            context: { node_id: 'node-id', mastery_level: 1 },
            complete: false,
            progress: 0,
            time_spent: 0,
            pastattempts: [],
            totalattempts: 0,
          },
        });
      }
      return Promise.resolve({ data: url.includes('diff') ? currentTry : [currentTry] });
    });
    ContentNodeResource.fetchTree.mockResolvedValue({ children: { results: [] } });
    ContentNodeResource.fetchRecommendationsFor.mockResolvedValue([]);
  });

  describe.each([
    ['practice quiz', Modalities.QUIZ, QuizRenderer.$trs.submitExam.message],
    ['survey', Modalities.SURVEY, QuizRenderer.$trs.submitSurvey.message],
  ])('in a %s', (_, modality, submitLabel) => {
    async function answerAfterError() {
      const page = renderPage(makeContent({ modality }));
      await fireEvent.click(await screen.findByRole('button', { name: BREAK }));
      await fireEvent.click(
        screen.getByRole('button', { name: QuizRenderer.$trs.nextQuestion.message }),
      );
      await fireEvent.click(screen.getByRole('button', { name: ANSWER }));
      await fireEvent.click(screen.getByRole('button', { name: submitLabel }));
      return page;
    }

    it('saves the answer to a later question', async () => {
      await answerAfterError();

      await waitFor(() =>
        expect(savedInteractions()).toContainEqual(expect.objectContaining({ item: 'item-2' })),
      );
    });

    it('saves the submission and opens the completion modal', async () => {
      await answerAfterError();
      await flushPromises();
      const updatesBeforeSubmit = sessionUpdates().length;
      sessionComplete = true;

      const submitDialog = screen.getByRole('dialog');
      await fireEvent.click(within(submitDialog).getByRole('button', { name: submitLabel }));

      await waitFor(() => expect(sessionUpdates()).toHaveLength(updatesBeforeSubmit + 1));
      const submission = sessionUpdates()[updatesBeforeSubmit];
      expect(submission.data.progress_delta).toBe(0.999);
      expect(await screen.findByRole('dialog', { name: RESOURCE_COMPLETED })).toBeInTheDocument();
    });

    it('emits the error once', async () => {
      const { emitted } = await answerAfterError();

      expect(emitted().error).toEqual([['renderer error']]);
    });
  });

  describe('in an exercise', () => {
    it('saves the error attempt', async () => {
      renderPage(makeContent({}));
      await fireEvent.click(await screen.findByRole('button', { name: BREAK }));

      await waitFor(() =>
        expect(savedInteractions()).toContainEqual(
          expect.objectContaining({ item: 'item-1', error: true }),
        ),
      );
    });

    it('saves the attempt on the next question', async () => {
      const { emitted } = renderPage(makeContent({}));
      await fireEvent.click(await screen.findByRole('button', { name: BREAK }));

      await fireEvent.click(
        within(await screen.findByRole('alert')).getByText(
          AssessmentWrapper.$trs.tryDifferentQuestion.message,
        ),
      );
      await fireEvent.click(
        screen.getByRole('button', { name: AssessmentWrapper.$trs.check.message }),
      );

      await waitFor(() =>
        expect(savedInteractions()).toContainEqual(
          expect.objectContaining({ item: 'item-2', correct: 1 }),
        ),
      );
      expect(emitted().error).toEqual([['renderer error']]);
    });
  });
});
