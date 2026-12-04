import ContentNodeResource from 'kolibri-common/apiResources/ContentNodeResource';
import store from '../../../store';
import { questionRootRedirectHandler } from '../handlers';

jest.mock('kolibri-common/apiResources/ContentNodeResource');
jest.mock('../../../store', () => ({
  state: { classSummary: { contentMap: { 'exercise-id': { node_id: 'node-id' } } } },
  commit: jest.fn(),
  dispatch: jest.fn(),
}));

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
