import { setClasses } from '../useLearnerResources';
import useContentNodeProgress from '../useContentNodeProgress';

describe('setClasses', () => {
  it("stores a lesson resource's question counts in contentNodeProgressMetaDataMap", () => {
    const contentId = 'practice-quiz-content-id';
    const questionCounts = {
      num_question_answered: 1,
      num_question_answered_correctly: 1,
      total_questions: 3,
    };

    setClasses([
      {
        id: 'class-1',
        lessons: [
          {
            id: 'lesson-1',
            resources: [
              {
                contentnode_id: 'node-1',
                content_id: contentId,
                progress: 1 / 3,
                contentnode: { id: 'node-1', content_id: contentId },
                ...questionCounts,
              },
            ],
          },
        ],
      },
    ]);

    const { contentNodeProgressMetaDataMap } = useContentNodeProgress();
    expect(contentNodeProgressMetaDataMap[contentId]).toEqual(questionCounts);
  });
});
