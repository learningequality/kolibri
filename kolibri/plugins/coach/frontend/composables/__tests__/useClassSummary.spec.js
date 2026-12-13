import store from '../../store';
import { checkClassSummaryRecords } from '../useClassSummary';

jest.mock('../../store', () => ({
  state: {
    classSummary: {
      id: 'class_1',
      learnerMap: { learner_1: { id: 'learner_1' } },
      lessonMap: { lesson_1: { id: 'lesson_1' } },
      examMap: { quiz_1: { id: 'quiz_1' } },
      groupMap: { group_1: { id: 'group_1' } },
      contentMap: { resource_1: { id: 'resource_1' } },
    },
  },
  dispatch: jest.fn(),
}));

describe('checkClassSummaryRecords', () => {
  beforeEach(() => {
    store.dispatch.mockClear();
  });

  it('returns true when all present route params exist in classSummary', () => {
    const result = checkClassSummaryRecords({
      classId: 'class_1',
      learnerId: 'learner_1',
      lessonId: 'lesson_1',
      quizId: 'quiz_1',
      groupId: 'group_1',
      resourceId: 'resource_1',
    });
    expect(result).toBe(true);
    expect(store.dispatch).not.toHaveBeenCalled();
  });

  it.each([
    ['learnerId', 'missing_learner'],
    ['lessonId', 'missing_lesson'],
    ['quizId', 'missing_quiz'],
    ['groupId', 'missing_group'],
    ['resourceId', 'missing_resource'],
  ])('dispatches handleError and returns false when %s is missing', (param, value) => {
    const result = checkClassSummaryRecords({
      classId: 'class_1',
      [param]: value,
    });
    expect(result).toBe(false);
    expect(store.dispatch).toHaveBeenCalledWith('handleError', `Missing ${param}: ${value}`);
  });

  it('returns true without dispatching when classSummary is for a different class', () => {
    const result = checkClassSummaryRecords({
      classId: 'other_class',
      learnerId: 'missing_learner',
    });
    expect(result).toBe(true);
    expect(store.dispatch).not.toHaveBeenCalled();
  });
});
