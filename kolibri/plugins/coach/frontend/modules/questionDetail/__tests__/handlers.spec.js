import ContentNodeResource from 'kolibri-common/apiResources/ContentNodeResource';
import { fetchExamWithContent } from 'kolibri-common/quizzes/utils';
import store from '../../../store';
import { questionRootRedirectHandler } from '../handlers';

jest.mock('kolibri-common/apiResources/ContentNodeResource');
jest.mock('kolibri-common/quizzes/utils');
jest.mock('../../../store', () => ({
  state: {
    classSummary: {
      examMap: { quiz: { id: 'quiz' } },
      contentMap: { 'exercise-id': { node_id: 'node-id' } },
    },
  },
  commit: jest.fn(),
  dispatch: jest.fn(),
}));

function questionDetailTitle(question) {
  fetchExamWithContent.mockResolvedValue({
    exam: { id: 'quiz', question_sources: [{ questions: [question] }] },
  });
  return questionRootRedirectHandler(
    { quizId: 'quiz', questionId: question.item },
    'QUESTION',
    jest.fn(),
  ).then(() => {
    const [, state] = store.commit.mock.calls.find(([type]) => type === 'questionDetail/SET_STATE');
    return state.title;
  });
}

describe('questionDetail/handlers for a quiz', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    ContentNodeResource.retrieve.mockResolvedValue({ id: 'ex1', title: 'Adding fractions' });
    store.dispatch.mockResolvedValue([{ id: 'learner' }]);
  });

  it('titles the question with its exercise name when it has no title', async () => {
    const title = await questionDetailTitle({
      item: 'q1:ex1',
      exercise_id: 'ex1',
      counter_in_exercise: 5,
      title: '',
    });
    expect(title).toBe('Adding fractions (5)');
  });
});

describe('questionDetail/handlers for an exercise', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    ContentNodeResource.retrieve.mockResolvedValue({
      title: 'Adding fractions',
      assessmentmetadata: { assessment_item_ids: ['a', 'b', 'c'] },
    });
    store.dispatch.mockResolvedValue([{ id: 'learner' }]);
  });

  it('numbers the question from 1 by its position in the exercise', async () => {
    await questionRootRedirectHandler(
      { exerciseId: 'exercise-id', questionId: 'b' },
      'QUESTION',
      jest.fn(),
    );

    expect(store.commit).toHaveBeenCalledWith(
      'questionDetail/SET_STATE',
      expect.objectContaining({ title: 'Adding fractions (2)' }),
    );
  });
});

describe('questionDetail/handlers questionRootRedirectHandler', () => {
  it('redirects without a learner when no learner is listed', async () => {
    ContentNodeResource.retrieve.mockResolvedValue({
      assessmentmetadata: { assessment_item_ids: ['question-id'] },
    });
    store.dispatch.mockResolvedValue([]);
    const next = jest.fn();

    await questionRootRedirectHandler(
      { exerciseId: 'exercise-id', questionId: 'question-id' },
      'QUESTION_REPORT',
      next,
    );

    expect(store.dispatch).not.toHaveBeenCalledWith('handleCoachPageError', expect.anything());
    expect(next).toHaveBeenCalledWith({
      name: 'QUESTION_REPORT',
      params: {
        exerciseId: 'exercise-id',
        questionId: 'question-id',
        learnerId: undefined,
        interactionIndex: 0,
      },
    });
  });
});
