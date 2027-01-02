import { setClasses } from '../useLearnerResources';
import useContentNodeProgress from '../useContentNodeProgress';

jest.mock('kolibri-common/apiResources/ContentNodeResource');

describe('useLearnerResources setClasses progress counts', () => {
  it('stores lesson resource question counts in contentNodeProgressMetaDataMap', () => {
    const { contentNodeProgressMetaDataMap } = useContentNodeProgress();

    setClasses([
      {
        id: 'class-1',
        lessons: [
          {
            id: 'lesson-1',
            resources: [
              {
                contentnode_id: 'node-1',
                progress: 0.33,
                num_question_answered: 1,
                num_question_answered_correctly: 1,
                total_questions: 3,
                contentnode: {
                  id: 'node-1',
                  content_id: 'quiz-content-1',
                },
              },
            ],
          },
        ],
        exams: [],
      },
    ]);

    expect(contentNodeProgressMetaDataMap['quiz-content-1']).toEqual({
      num_question_answered: 1,
      num_question_answered_correctly: 1,
      total_questions: 3,
    });
  });
});
