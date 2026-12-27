import { createTranslator } from 'kolibri/utils/i18n';

export default createTranslator('PerseusInternalMessages', {
  characterCount:
    '{num, plural, one {{ used, number } / { num, number } Character} other {{ used, number } / { num, number } Characters}}',
  closeKeypad: 'close math keypad',
  openKeypad: 'open math keypad',
  mathInputBox: 'Math input box',
  removeHighlight: 'Remove highlight',
  addHighlight: 'Add highlight',
  hintPos: 'Hint #{ pos }',
  errorRendering: 'Error rendering: { error }',
  APPROXIMATED_PI_ERROR:
    'Your answer is close, but you may have approximated pi. Enter your answer as a multiple of pi, like 12 pi or 2/3 pi',
  EMPTY_RESPONSE_ERROR: 'There are still more parts of this question to answer.',
  EXTRA_SYMBOLS_ERROR:
    'We could not understand your answer. Please check your answer for extra text or symbols.',
  NEEDS_TO_BE_SIMPLFIED_ERROR: 'Your answer is almost correct, but it needs to be simplified.',
  MISSING_PERCENT_ERROR:
    'Your answer is almost correct, but it is missing a <code>\\\\\\\\%</code> at the end.',
  MULTIPLICATION_SIGN_ERROR: {
    message:
      "I'm a computer. I only understand multiplication if you use an asterisk (*) as the multiplication sign.",
    context:
      'Feel free to skip translating the first sentence, just make clear the necessity to use the asterisk (*) as the multiplication sign.',
  },
  USER_INPUT_EMPTY: 'Your answer is empty.',
  USER_INPUT_TOO_LONG: 'Please shorten your response.',
  WRONG_CASE_ERROR: {
    message: 'Your answer includes use of a variable with the wrong case.',
    context: 'Refers to capitalization of the variables.',
  },
  WRONG_LETTER_ERROR: {
    message: 'Your answer includes a wrong variable letter.',
    context:
      "Refers to variables in algebra, and assumes that the variable name is always just one letter (like 'a' , 'b', etc.) ",
  },
  invalidSelection: 'Select an answer for every row.',
  INVALID_CHOICE_SELECTION: 'Invalid choice selection',
  ERROR_TITLE: 'Oops!',
  ERROR_MESSAGE: "Sorry, I don't understand that!",
  hints: 'Hints',
  getAnotherHint: 'Get another hint',
  unsupportedWidget:
    "Sorry, this part of the question is no longer available. 😅 Don't worry, you won't be graded on this part. Keep going!",
  keepTrying: 'Keep trying',
  tryAgain: 'Try again',
  check: 'Check',
  correctExcited: 'Correct!',
  nextQuestion: 'Next question',
  skipToTitle: 'Skip to { title }',
  current: 'Current',
  correct: 'Correct',
  correctSelected: 'Correct (selected)',
  incorrect: 'Incorrect',
  incorrectSelected: 'Incorrect (selected)',
  hideExplanation: 'Hide explanation',
  explain: 'Explain',
  INVALID_MESSAGE_PREFIX: "We couldn't check your answer.",
  DEFAULT_INVALID_MESSAGE_1: 'It looks like you left something blank or ',
  DEFAULT_INVALID_MESSAGE_2: 'entered in an invalid answer.',
  integerExample: 'an integer (like $-3$ or $45$)',
  properExample: 'a proper fraction (like $1/3$ or $12/13$)',
  simplifiedProperExample: 'a simplified proper fraction (like $1/2$ or $3/4$)',
  improperExample: 'an improper fraction (like $3/2$ or $17/15$)',
  simplifiedImproperExample: 'a simplified improper fraction (like $5/4$ or $9/8$)',
  mixedExample: 'a mixed number (like $1\\\\\\\\ 3/4$ or $2\\\\\\\\ 5/6$)',
  decimalExample: 'an exact decimal (like $-0.85$ or $3.14$)',
  percentExample: 'a percent (like $6\\\\\\\\%$ or $12.34\\\\\\\\%$)',
  piExample: 'a multiple of pi (like $2/3$ pi or $5$ pi)',
  yourAnswer: '**Your answer should be** ',
  yourAnswerCanBe: '**Your answer can be** ',
  yourAnswerLabel: 'Your answer:',
  addPoints: 'Click to add points',
  addVertices: 'Click to add vertices',
  tapMultiple: 'Tap each dot on the image to select all answers that apply.',
  tapSingle: 'Tap each dot on the image to select an answer.',
  clickMultiple: 'Click each dot on the image to select all answers that apply.',
  clickSingle: 'Click each dot on the image to select an answer.',
  choices: 'Choices:',
  answers: '{num, plural, one {{ num, number } answer} other {{ num, number } answers}}',
  hideAnswersToggleLabel: 'Hide answer choices',
  moves: '{num, plural, one {Moves: { num, number }} other {Moves: { num, number }}}',
  clickTiles: 'Click on the tiles to change the lights.',
  turnOffLights: 'You must turn on all of the lights to continue.',
  fillAllCells: 'Make sure you fill in all cells in the matrix.',
  molecularDrawing: {
    message: 'A molecular structure drawing. SMILES notation: { content }',
    context:
      'SMILES refer to https://en.wikipedia.org/wiki/Simplified_molecular-input_line-entry_system',
  },
  switchDirection: 'Switch direction',
  circleOpen: 'Make circle open',
  circleFilled: 'Make circle filled',
  numDivisions: 'Number of divisions:',
  divisions: 'Please make sure the number of divisions is in the range { divRangeString }.',
  dragHandles: 'Drag handles to make graph',
  tapAddPoints: 'Tap to add points',
  false: 'False',
  true: 'True',
  no: 'No',
  yes: 'Yes',
  chooseCorrectNum: 'Please choose the correct number of answers.',
  notNoneOfTheAbove: "'None of the above' may not be selected when other answers are selected.",
  noneOfTheAbove: 'None of the above',
  chooseNumAnswers: 'Choose { numCorrect } answers:',
  chooseAllAnswers: 'Choose all answers that apply:',
  chooseOneAnswer: 'Choose 1 answer:',
  required: 'Required',
  choiceCheckedCorrect: '(Choice { letter }, Checked, Correct)',
  choiceCorrect: '(Choice { letter }, Correct)',
  choiceCheckedIncorrect: '(Choice { letter }, Checked, Incorrect)',
  choiceIncorrect: '(Choice { letter }, Incorrect)',
  choiceChecked: '(Choice { letter }, Checked)',
  choice: '(Choice { letter })',
  notSelected: {
    message: 'not selected',
    context: 'Screen reader announcement for a choice that is not selected',
  },
  choicesSelected:
    '{num, plural, one {{ num, number } choice selected} other {{ num, number } choices selected}}',
  bringBack: {
    message: 'Bring back',
    context:
      'Tooltip that informs the user that they can revert the crossing out they performed on an  options in the multiple choice type of question.',
  },
  openMenuForChoice: {
    message: 'Open menu for Choice { letter }',
    context:
      "'Choice' refers to the option/answer the user has previously chosen in a multiple choice type of a question. Some of the answers may have a menu available and this string is the label indicating that the user can open that menu.",
  },
  letters: {
    message: 'A B C D E F G H I J K L M N O P Q R S T U V W X Y Z',
    context:
      'This is a list of single-character labels that will appear in front of multiple-choice options. For instance, a multiple-choice question with three options would display (A) first option (B) second option (C) third option. There must be spaces between each of the different characters. The characters will show up next to options in the order that they are listed here. Most multiple choice questions have 5 or fewer options.',
  },
  scrollAnswers: 'Scroll Answers',
  scrollStart: 'Scroll to view start of the content',
  scrollEnd: 'Scroll to view the end of the content',
  rightArrow: 'Right arrow',
  dontUnderstandUnits: "I couldn't understand those units.",
  checkSigFigs: 'Check your significant figures.',
  answerNumericallyIncorrect: 'That answer is numerically incorrect.',
  checkUnits: 'Check your units.',
  dontUnderstand: "I don't understand that",
  loading: 'Loading...',
  videoTranscript: 'See video transcript',
  somethingWrong: 'Something went wrong.',
  videoWrapper: 'Khan Academy video wrapper',
  pythonProgram: 'Python program',
  computerScienceProgram: 'Computer science program',
  embeddedContent: 'Embedded content',
  mathInputTitle: 'mathematics keyboard',
  mathInputDescription: 'Use keyboard/mouse to interact with math-based input fields',
  sin: {
    message: 'sin',
    context:
      'A label for a button that will allow the user to input a sine function (shorthand version).',
  },
  cos: {
    message: 'cos',
    context:
      'A label for a button that will allow the user to input a cosine function (shorthand version).',
  },
  tan: {
    message: 'tan',
    context:
      'A label for a button that will allow the user to input a tangent function (shorthand version).',
  },
  simulationLoadFail: 'Sorry, this simulation cannot load.',
  simulationLocaleWarning: "Sorry, this simulation isn't available in your language.",
  openInNewTab: 'Open simulation in a new tab',
  fullscreen: 'Fullscreen',
  exitFullscreen: 'Exit fullscreen',
  selectAnAnswer: 'Select an answer',
  addPoint: 'Add Point',
  removePoint: 'Remove Point',
  graphKeyboardPrompt: 'Press Shift + Enter to interact with the graph',
  ungradedInteractiveGraph:
    'Use this graph to check your thinking, but it does not count as your answer.',
  srInteractiveElements: 'Interactive elements: { elements }',
  srNoInteractiveElements: 'No interactive elements',
  closePolygon: {
    message: 'Close shape',
    context:
      'Button label for the button that closes an incomplete polygon created by the user in the interactive graph widget.',
  },
  openPolygon: {
    message: 'Re-open shape',
    context:
      'Button label for the button that opens a closed polygon created by the user in the interactive graph widget.',
  },
  srGraphInstructions: {
    message:
      'Enable Forms or Focus mode and use the Tab key to move through the interactive elements in the graph. When an interactive element has focus, use Arrow keys to move it.',
    context:
      'Screen reader-only instructions for using the keyboard to move through the interactive elements in the interactive graph widget.',
  },
  srUnlimitedGraphInstructions: {
    message:
      'Press Shift + Enter to interact with the graph. Enable Forms or Focus mode and use the Tab key to move through the interactive elements in the graph and access the graph Action Bar. When an interactive element has focus, use Arrow keys to move it or use the Delete key to remove it from the graph. Use the buttons in the Action Bar to add or adjust elements within the graph.',
    context:
      "Screen reader-only instructions for using the keyboard to move through the 'unlimited' (addable/deletable by the user) interactive elements in the interactive graph widget.",
  },
  srPointAtCoordinates: {
    message: 'Point { pointLabel } at { x } comma { y }.',
    context:
      "Aria label for an interactive Point element in the interactive graph widget. { pointLabel } is the author-provided custom label for the point (e.g. 'A'), or the count for its order in the points (e.g. 'Point 1 at 0 comma 0'). Coordinate (x, y) is written out as 'x comma y'.",
  },
  srCircleGraph: {
    message: 'A circle on a coordinate plane.',
    context:
      'Aria label for the container containing the Circle and its interactive elements in the interactive graph widget.',
  },
  srCircleShape: {
    message: 'Circle. The center point is at { centerX } comma { centerY }.',
    context: 'Aria label for the interactive Circle element in the interactive graph widget.',
  },
  srCircleRadiusPointRight: {
    message: 'Right radius endpoint at { radiusPointX } comma { radiusPointY }.',
    context:
      "Aria label for the interactive Point element that represents the radius endpoint when it's on the right side of the Circle in the interactive graph widget.",
  },
  srCircleRadiusPointLeft: {
    message: 'Left radius endpoint at { radiusPointX } comma { radiusPointY }.',
    context:
      "Aria label for the interactive Point element that represents the radius endpoint when it's on the left side of the Circle in the interactive graph widget.",
  },
  srCircleRadiusPointRightWithLabel: {
    message: 'Right radius endpoint { pointLabel } at { radiusPointX } comma { radiusPointY }.',
    context:
      "Aria label for the interactive Point element that represents the radius endpoint when it's on the right side of the Circle in the interactive graph widget, including the author's custom point label.",
  },
  srCircleRadiusPointLeftWithLabel: {
    message: 'Left radius endpoint { pointLabel } at { radiusPointX } comma { radiusPointY }.',
    context:
      "Aria label for the interactive Point element that represents the radius endpoint when it's on the left side of the Circle in the interactive graph widget, including the author's custom point label.",
  },
  srCircleRadius: {
    message: 'Circle radius is { radius }.',
    context:
      'Screen reader description for the radius of the Circle in the interactive graph widget.',
  },
  srCircleOuterPoints: {
    message:
      'Points on the circle at { point1X } comma { point1Y }, { point2X } comma { point2Y }, { point3X } comma { point3Y }, { point4X } comma { point4Y }.',
    context:
      'Screen reader description for four key points on the Circle in the interactive graph widget.',
  },
  srLinearGraph: {
    message: 'A line on a coordinate plane.',
    context:
      'Aria label for the container containing the Line and its interactive elements in the interactive graph widget.',
  },
  srLinearGraphPoints: {
    message:
      'The line has two points, point 1 at { point1X } comma { point1Y } and point 2 at { point2X } comma { point2Y }.',
    context:
      'Screen reader description for the two points defining the Line in the interactive graph widget.',
  },
  srLinearGraphSlopeIncreasing: {
    message: 'Its slope increases from left to right.',
    context:
      'Screen reader description for the upward slope of the Line in the interactive graph widget.',
  },
  srLinearGraphSlopeDecreasing: {
    message: 'Its slope decreases from left to right.',
    context:
      'Screen reader description for the downward slope of the Line in the interactive graph widget.',
  },
  srLinearGraphSlopeHorizontal: {
    message: 'Its slope is zero.',
    context:
      'Screen reader description for the slope of a horizontal Line in the interactive graph widget.',
  },
  srLinearGraphSlopeVertical: {
    message: 'Its slope is undefined.',
    context:
      'Screen reader description for the slope of a vertical Line in the interactive graph widget.',
  },
  srLinearGraphXOnlyIntercept: {
    message: 'The line crosses the X-axis at { xIntercept } comma 0.',
    context:
      'Screen reader description for the intercept of the Line in the interactive graph widget when it only intersects the X-axis.',
  },
  srLinearGraphYOnlyIntercept: {
    message: 'The line crosses the Y-axis at 0 comma { yIntercept }.',
    context:
      'Screen reader description for the intercept of the Line in the interactive graph widget when it only intersects the Y-axis.',
  },
  srLinearGraphBothIntercepts: {
    message:
      'The line crosses the X-axis at { xIntercept } comma 0 and the Y-axis at 0 comma { yIntercept }.',
    context:
      'Screen reader description for the intercepts of the Line in the interactive graph widget when it intersects both the X-axis and Y-axis.',
  },
  srLinearGraphOriginIntercept: {
    message: "The line crosses the X and Y axes at the graph's origin.",
    context:
      'Screen reader description for the intercept of the Line in the interactive graph widget when it intersects both the X-axis and Y-axis at the origin.',
  },
  srLinearGrabHandle: {
    message:
      'Line going through point { point1X } comma { point1Y } and point { point2X } comma { point2Y }.',
    context:
      'Aria label for the interactive segment that allows the user to move the whole Line in the interactive graph widget.',
  },
  srAngleStartingSide: {
    message: 'Point { pointLabel }, starting side at { x } comma { y }.',
    context:
      'Aria label for the interactive Point on the starting side of the Angle in the interactive graph widget.',
  },
  srAngleEndingSide: {
    message: 'Point { pointLabel }, ending side at { x } comma { y }.',
    context:
      'Aria label for the interactive Point on the ending side of the Angle in the interactive graph widget.',
  },
  srAngleVertexWithAngleMeasure: {
    message: 'Point { pointLabel }, vertex at { x } comma { y }. Angle { angleMeasure } degrees.',
    context:
      'Aria label for the interactive Point at the vertex of the Angle in the interactive graph widget.',
  },
  srAngleGraphAriaLabel: {
    message: 'An angle on a coordinate plane.',
    context:
      'Aria label for the container containing the Angle and its interactive elements in the interactive graph widget.',
  },
  srAngleGraphAriaDescription: {
    message:
      'The angle measure is { angleMeasure } degrees with a vertex at { vertexX } comma { vertexY }, a point on the starting side at { startingSideX } comma { startingSideY } and a point on the ending side at { endingSideX } comma { endingSideY }',
    context:
      'Screen reader description for the measure of the Angle in the interactive graph widget.',
  },
  srAngleInteractiveElements: {
    message:
      'An angle formed by 3 points. The vertex is at { vertexX } comma { vertexY }. The starting side point is at { startingSideX } comma { startingSideY }. The ending side point is at { endingSideX } comma { endingSideY }.',
    context:
      'Screen reader description of all the elements available to interact with within the Angle graph in the interactive graph widget.',
  },
  srSingleSegmentGraphAriaLabel: {
    message: 'A line segment on a coordinate plane.',
    context:
      'Aria label for the container containing one Line Segment in the interactive graph widget.',
  },
  srMultipleSegmentGraphAriaLabel: {
    message: '{ countOfSegments } line segments on a coordinate plane.',
    context:
      'Aria label for the container containing multiple Line Segments in the interactive graph widget.',
  },
  srMultipleSegmentIndividualLabel: {
    message:
      'Segment { indexOfSegment }: Endpoint 1 at { point1X } comma { point1Y }. Endpoint 2 at { point2X } comma { point2Y }.',
    context:
      "Screen reader description for one individual Line Segment in the interactive graph widget, including the count for its order in the segments (e.g. 'Segment 1', 'Segment 2', etc.)",
  },
  srSingleSegmentLabel: {
    message:
      'Endpoint 1 at { point1X } comma { point1Y }. Endpoint 2 at { point2X } comma { point2Y }.',
    context:
      'Screen reader description for one individual Line Segment in the interactive graph widget.',
  },
  srSegmentLength: {
    message: 'Segment length { length } units.',
    context:
      'Screen reader description for the length of a Line Segment in the interactive graph widget.',
  },
  srSingleSegmentGraphEndpointAriaLabel: {
    message: 'Endpoint { pointLabel } at { x } comma { y }.',
    context:
      'Screen reader description for the endpoint of a Line Segment in the interactive graph widget when there is only one segment.',
  },
  srMultipleSegmentGraphEndpointAriaLabel: {
    message: 'Endpoint { pointLabel } on segment { indexOfSegment } at { x } comma { y }.',
    context:
      "Screen reader description for the endpoint of a Line Segment in the interactive graph widget when there are multiple segments. Includes the count for the segment's order (e.g. 'Segment 1', 'Segment 2', etc.).",
  },
  srSegmentGrabHandle: {
    message: 'Segment from { point1X } comma { point1Y } to { point2X } comma { point2Y }.',
    context:
      'Aria label for the interactive segment that allows the user to move the whole Line Segment in the interactive graph widget.',
  },
  srLinearSystemGraph: {
    message: 'Two lines on a coordinate plane.',
    context:
      'Aria label for the container containing two lines as part of a Linear System in the interactive graph widget.',
  },
  srLinearSystemPoints: {
    message:
      'Line { lineNumber } has two points, point 1 at { point1X } comma { point1Y } and point 2 at { point2X } comma { point2Y }.',
    context:
      'Screen reader description for the points of a line in the Linear System in the interactive graph widget.',
  },
  srLinearSystemPoint: {
    message: 'Point { pointLabel } on line { lineNumber } at { x } comma { y }.',
    context:
      'Screen reader description for a point on a line in the Linear System in the interactive graph widget.',
  },
  srLinearSystemGrabHandle: {
    message:
      'Line { lineNumber } going through point { point1X } comma { point1Y } and point { point2X } comma { point2Y }.',
    context:
      'Aria label for the interactive segment that allows the user to move a whole line in the Linear System in the interactive graph widget.',
  },
  srLinearSystemIntersection: {
    message: 'Line 1 and line 2 intersect at point { x } comma { y }.',
    context:
      'Screen reader description for the intersection of two lines in the Linear System in the interactive graph widget.',
  },
  srLinearSystemParallel: {
    message: 'Line 1 and line 2 are parallel.',
    context:
      'Screen reader description when two lines are parallel in the Linear System in the interactive graph widget.',
  },
  srRayGraph: {
    message: 'A ray on a coordinate plane.',
    context:
      'Screen reader description for the container containing a Ray in the interactive graph widget.',
  },
  srRayPoints: {
    message:
      'The endpoint is at { point1X } comma { point1Y } and the ray goes through point { point2X } comma { point2Y }.',
    context: 'Screen reader description for the points of a ray in the interactive graph widget.',
  },
  srRayGrabHandle: {
    message:
      'Ray with endpoint { point1X } comma { point1Y } going through point { point2X } comma { point2Y }.',
    context:
      'Aria label for the interactive segment that allows the user to move the whole Ray in the interactive graph widget.',
  },
  srRayEndpoint: {
    message: 'Endpoint at { x } comma { y }.',
    context:
      'Aria label for the initial point of a Ray (the point at which the ray starts) in the interactive graph widget.',
  },
  srRayEndpointWithLabel: {
    message: 'Endpoint { pointLabel } at { x } comma { y }.',
    context:
      "Aria label for the initial point of a Ray (the point at which the ray starts) in the interactive graph widget. { pointLabel } is an author-provided custom label for the point (e.g. 'A').",
  },
  srRayTerminalPoint: {
    message: 'Through point at { x } comma { y }.',
    context:
      'Aria label for the point that determines the direction of the Ray in the interactive graph widget. The ray passes through this point.',
  },
  srRayTerminalPointWithLabel: {
    message: 'Through point { pointLabel } at { x } comma { y }.',
    context:
      "Aria label for the point that determines the direction of the Ray in the interactive graph widget. The ray passes through this point. { pointLabel } is an author-provided custom label for the point (e.g. 'A').",
  },
  srVectorGraph: {
    message: 'A vector on a coordinate plane.',
    context:
      'Screen reader description for the container containing a Vector in the interactive graph widget.',
  },
  srVectorPoints: {
    message:
      'The tail is at { tailX } comma { tailY } and the head is at { headX } comma { headY }.',
    context:
      'Screen reader description for the tail and head of a vector in the interactive graph widget.',
  },
  srVectorHeadPoint: {
    message: 'Vector head at { x } comma { y }.',
    context:
      'Aria label for the head point of a Vector (the point with the arrowhead) in the interactive graph widget.',
  },
  srVectorMagnitudeDirection: {
    message:
      'The vector has a magnitude of { magnitude } and a direction of { direction } degrees.',
    context:
      "Screen reader description of a vector's magnitude (length) and direction (angle in degrees, measured counterclockwise from the positive x-axis) in the interactive graph widget.",
  },
  srVectorGrabHandle: {
    message: 'Vector from { tailX } comma { tailY } to { headX } comma { headY }.',
    context:
      'Aria label for the interactive segment that allows the user to move the whole Vector in the interactive graph widget.',
  },
  srQuadraticGraph: {
    message: 'A parabola on a 4-quadrant coordinate plane.',
    context:
      'Aria label for the container containing a Quadratic function in the interactive graph widget.',
  },
  srQuadraticFaceUp: {
    message: 'The parabola opens upward.',
    context:
      'Screen reader description for the direction of the Quadratic function in the interactive graph widget when it opens upward.',
  },
  srQuadraticFaceDown: {
    message: 'The parabola opens downward.',
    context:
      'Screen reader description for the direction of the Quadratic function in the interactive graph widget when it opens downward.',
  },
  srQuadraticGraphVertexOrigin: {
    message: 'Vertex is at the origin.',
    context:
      'Screen reader description for the Quadratic function in the interactive graph widget when its vertex is at the origin.',
  },
  srQuadraticGraphVertexXAxis: {
    message: 'Vertex is on the X-axis.',
    context:
      'Screen reader description for the Quadratic function in the interactive graph widget when its vertex is on the X-axis.',
  },
  srQuadraticGraphVertexYAxis: {
    message: 'Vertex is on the Y-axis.',
    context:
      'Screen reader description for the Quadratic function in the interactive graph widget when its vertex is on the Y-axis.',
  },
  srQuadraticGraphVertexQuadrant: {
    message: 'Vertex is in quadrant { quadrant }.',
    context:
      'Screen reader description for the Quadratic function in the interactive graph widget when its vertex is in a specific quadrant (quadrant 1, 2, 3, or 4).',
  },
  srQuadraticTwoXIntercepts: {
    message: 'The X-intercepts are at { intercept1 } comma 0 and { intercept2 } comma 0.',
    context:
      'Screen reader description for the X-intercepts of the Quadratic function in the interactive graph widget when there are two X-intercepts.',
  },
  srQuadraticOneXIntercept: {
    message: 'The X-intercept is at { intercept } comma 0.',
    context:
      'Screen reader description for the X-intercept of the Quadratic function in the interactive graph widget when there is only one X-intercept.',
  },
  srQuadraticYIntercept: {
    message: 'The Y-intercept is at 0 comma { intercept }.',
    context:
      'Screen reader description for the Y-intercept of the Quadratic function in the interactive graph widget.',
  },
  srQuadraticPointOrigin: {
    message: 'Point { pointLabel } on parabola at the origin.',
    context:
      'Aria label for an interactive Point on the Quadratic function in the interactive graph widget when the Point is at the origin.',
  },
  srQuadraticPointAxis: {
    message: 'Point { pointLabel } on parabola at { x } comma { y }.',
    context:
      'Aria label for an interactive Point on the Quadratic function in the interactive graph widget when the Point is on the X-axis or Y-axis.',
  },
  srQuadraticPointQuadrant: {
    message: 'Point { pointLabel } on parabola in quadrant { quadrant } at { x } comma { y }.',
    context:
      'Aria label for an interactive Point on the Quadratic function in the interactive graph widget when the Point is in a specific quadrant.',
  },
  srQuadraticInteractiveElements: {
    message:
      'Parabola with points at { point1X } comma { point1Y }, { point2X } comma { point2Y }, and { point3X } comma { point3Y }.',
    context:
      'Screen reader description of all the elements available to interact with within the Quadratic function in the interactive graph widget.',
  },
  srPolygonGraph: {
    message: 'A polygon.',
    context:
      "Aria label for the container containing a Polygon in the interactive graph widget when it's on a plane/grid without axes.",
  },
  srPolygonGraphCoordinatePlane: {
    message: 'A polygon on a coordinate plane.',
    context:
      "Aria label for the container containing a Polygon in the interactive graph widget when it's on a coordinate plane.",
  },
  srPolygonGraphPointsNum: {
    message: 'The polygon has { num } points.',
    context:
      'Screen reader description for the number of points in the Polygon in the interactive graph widget.',
  },
  srPolygonGraphPointsOne: {
    message: 'The polygon has 1 point.',
    context:
      'Screen reader description for the number of points in the Polygon in the interactive graph widget when there is only one point.',
  },
  srPolygonElementsNum: {
    message: 'A polygon with { num } points.',
    context:
      'Screen reader description for the Polygon in the interactive graph widget explaining that it has a certain number of points.',
  },
  srPolygonElementsOne: {
    message: 'A polygon with 1 point.',
    context:
      'Screen reader description for the Polygon in the interactive graph widget explaining that it has one point.',
  },
  srPolygonPointAngleApprox: {
    message: 'Angle approximately equal to { angle } degrees.',
    context:
      "Screen reader description for the angle of a point in the Polygon in the interactive graph widget when it's not an exact integer.",
  },
  srPolygonPointAngle: {
    message: 'Angle equal to { angle } degrees.',
    context:
      "Screen reader description for the angle of a point in the Polygon in the interactive graph widget when it's an integer.",
  },
  srPolygonSideLength: {
    message: 'A line segment, length equal to { length } units, connects to point { pointNum }.',
    context:
      'Screen reader description for the side of the Polygon in the interactive graph widget when its length is an exact integer.',
  },
  srPolygonSideLengthApprox: {
    message:
      'A line segment, length approximately equal to { length } units, connects to point { pointNum }.',
    context:
      'Screen reader description for the side of the Polygon in the interactive graph widget when its length is not an exact integer.',
  },
  srUnlimitedPolygonEmpty: {
    message: 'An empty coordinate plane.',
    context:
      'Screen reader description for the empty container that will eventually contain a Polygon in the interactive graph widget after the user has added points.',
  },
  srSinusoidGraph: {
    message: 'A sinusoid function on a coordinate plane.',
    context:
      'Aria label for the container containing a Sinusoid function in the interactive graph widget.',
  },
  srSinusoidRootPoint: {
    message: 'Midline intersection at { x } comma { y }.',
    context:
      'Aria label for the Point defining the midline intersection of the Sinusoid function in the interactive graph widget.',
  },
  srSinusoidRootPointWithLabel: {
    message: 'Midline intersection point { pointLabel } at { x } comma { y }.',
    context:
      "Aria label for the Point defining the midline intersection of the Sinusoid function in the interactive graph widget. { pointLabel } is an author-provided custom label for the point (e.g. 'A').",
  },
  srSinusoidMaxPoint: {
    message: 'Maximum point at { x } comma { y }.',
    context:
      'Aria label for the Point defining the maximum of the Sinusoid function in the interactive graph widget.',
  },
  srSinusoidMaxPointWithLabel: {
    message: 'Maximum point { pointLabel } at { x } comma { y }.',
    context:
      "Aria label for the Point defining the maximum of the Sinusoid function in the interactive graph widget. { pointLabel } is an author-provided custom label for the point (e.g. 'A').",
  },
  srSinusoidMinPoint: {
    message: 'Minimum point at { x } comma { y }.',
    context:
      'Aria label for the Point defining the minimum of the Sinusoid function in the interactive graph widget.',
  },
  srSinusoidMinPointWithLabel: {
    message: 'Minimum point { pointLabel } at { x } comma { y }.',
    context:
      "Aria label for the Point defining the minimum of the Sinusoid function in the interactive graph widget. { pointLabel } is an author-provided custom label for the point (e.g. 'A').",
  },
  srSinusoidFlatPoint: {
    message: 'Line through point at { x } comma { y }.',
    context:
      'Aria label for the Point defining the amplitude of the Sinusoid function in the interactive graph widget when the amplitude is 0.',
  },
  srSinusoidFlatPointWithLabel: {
    message: 'Line through point { pointLabel } at { x } comma { y }.',
    context:
      "Aria label for the Point defining the amplitude of the Sinusoid function in the interactive graph widget when the amplitude is 0. { pointLabel } is an author-provided custom label for the point (e.g. 'A').",
  },
  srSinusoidDescription: {
    message:
      'The graph shows a wave with a minimum value of { minValue } and a maximum value of { maxValue }. The wave completes a full cycle from { cycleStart } to { cycleEnd }.',
    context: 'Screen reader description of the Sinusoid function in the interactive graph widget.',
  },
  srSinusoidInteractiveElements: {
    message:
      'Sinusoid graph with midline intersection point at { point1X } comma { point1Y } and extremum point at { point2X } comma { point2Y }.',
    context:
      'Screen reader description of all the elements available to interact with within the Sinusoid function in the interactive graph widget.',
  },
  srExponentialGraph: {
    message: 'An exponential curve on a coordinate plane.',
    context:
      'Aria label for the container containing an Exponential function in the interactive graph widget.',
  },
  srExponentialPoint: {
    message: 'Point { pointLabel } on an exponential curve at { x } comma { y }.',
    context: 'Aria label for a Point on the Exponential function in the interactive graph widget.',
  },
  srExponentialDescriptionRightNeg: {
    message:
      'The curve passes through { point1X } comma { point1Y } and { point2X } comma { point2Y } as the curve approaches y equals { asymptoteY } from the right and extends to negative infinity.',
    context:
      'Screen reader description of the Exponential function in the interactive graph widget. Variant for a curve whose flat tail hugs the asymptote on the right and trails off toward negative infinity.',
  },
  srExponentialDescriptionLeftPos: {
    message:
      'The curve passes through { point1X } comma { point1Y } and { point2X } comma { point2Y } as the curve approaches y equals { asymptoteY } from the left and extends to positive infinity.',
    context:
      'Screen reader description of the Exponential function in the interactive graph widget. Variant for a curve whose flat tail hugs the asymptote on the left and trails off toward positive infinity.',
  },
  srExponentialAboveAsymptote: {
    message: 'The curve lies above the asymptote.',
    context:
      'Screen reader description noting that the Exponential curve lies entirely above its horizontal asymptote.',
  },
  srExponentialBelowAsymptote: {
    message: 'The curve lies below the asymptote.',
    context:
      'Screen reader description noting that the Exponential curve lies entirely below its horizontal asymptote.',
  },
  srExponentialNoCurve: {
    message:
      'No exponential curve can be drawn through { point1X } comma { point1Y } and { point2X } comma { point2Y } with a horizontal asymptote at y equals { asymptoteY }. Move both points to the same side of the asymptote to draw the curve.',
    context:
      'Screen reader description of the Exponential function in the interactive graph widget, used when the two points are positioned so that no exponential curve can be drawn (for example, the asymptote falls between them) and nothing is plotted.',
  },
  srExponentialIntercepts: {
    message:
      'The x-intercept is at { xIntercept } comma 0. The y-intercept is at 0 comma { yIntercept }.',
    context:
      'Screen reader description of the x- and y-intercepts of the Exponential function in the interactive graph widget.',
  },
  srExponentialYIntercept: {
    message: 'The y-intercept is at 0 comma { yIntercept }.',
    context:
      'Screen reader description of the y-intercept of the Exponential function in the interactive graph widget, used when the curve has no x-intercept.',
  },
  srExponentialInteractiveElements: {
    message:
      'Exponential graph with points at { point1X } comma { point1Y }, { point2X } comma { point2Y }, and a horizontal asymptote at y equals { asymptoteY }.',
    context:
      'Screen reader description of all the elements available to interact with within the Exponential function in the interactive graph widget.',
  },
  srExponentialAsymptote: {
    message: 'Horizontal asymptote at y equals { asymptoteY }',
    context:
      'Aria label for the draggable horizontal asymptote line in the Exponential function in the interactive graph widget.',
  },
  srLogarithmGraph: {
    message: 'A logarithmic curve on a coordinate plane.',
    context:
      'Aria label for the container containing a Logarithm function in the interactive graph widget.',
  },
  srLogarithmPoint: {
    message: 'Point { pointLabel } on a logarithmic curve at { x } comma { y }.',
    context: 'Aria label for a Point on the Logarithm function in the interactive graph widget.',
  },
  srLogarithmDescriptionRightNeg: {
    message:
      'The curve passes through { point1X } comma { point1Y } and { point2X } comma { point2Y } as the curve approaches x equals { asymptoteX } from the right and extends to negative infinity.',
    context:
      'Screen reader description of the Logarithm function in the interactive graph widget. Variant for a curve to the right of the asymptote that trails off toward negative infinity near it.',
  },
  srLogarithmDescriptionRightPos: {
    message:
      'The curve passes through { point1X } comma { point1Y } and { point2X } comma { point2Y } as the curve approaches x equals { asymptoteX } from the right and extends to positive infinity.',
    context:
      'Screen reader description of the Logarithm function in the interactive graph widget. Variant for a curve to the right of the asymptote that trails off toward positive infinity near it.',
  },
  srLogarithmDescriptionLeftNeg: {
    message:
      'The curve passes through { point1X } comma { point1Y } and { point2X } comma { point2Y } as the curve approaches x equals { asymptoteX } from the left and extends to negative infinity.',
    context:
      'Screen reader description of the Logarithm function in the interactive graph widget. Variant for a curve to the left of the asymptote that trails off toward negative infinity near it.',
  },
  srLogarithmDescriptionLeftPos: {
    message:
      'The curve passes through { point1X } comma { point1Y } and { point2X } comma { point2Y } as the curve approaches x equals { asymptoteX } from the left and extends to positive infinity.',
    context:
      'Screen reader description of the Logarithm function in the interactive graph widget. Variant for a curve to the left of the asymptote that trails off toward positive infinity near it.',
  },
  srLogarithmToRightOfAsymptote: {
    message: 'The curve is to the right of the asymptote.',
    context:
      'Screen reader description noting that the Logarithm curve lies to the right of its vertical asymptote.',
  },
  srLogarithmToLeftOfAsymptote: {
    message: 'The curve is to the left of the asymptote.',
    context:
      'Screen reader description noting that the Logarithm curve lies to the left of its vertical asymptote.',
  },
  srLogarithmNoCurve: {
    message:
      'No curve can be drawn through { point1X } comma { point1Y } and { point2X } comma { point2Y } with a vertical asymptote at x equals { asymptoteX }. Move both points to the same side of the asymptote to draw the curve.',
    context:
      'Screen reader description of the Logarithm function in the interactive graph widget, used when the two points are positioned so that no logarithm curve can be drawn (for example, the asymptote falls between them) and nothing is plotted.',
  },
  srLogarithmIntercepts: {
    message:
      'The x-intercept is at { xIntercept } comma 0. The y-intercept is at 0 comma { yIntercept }.',
    context:
      'Screen reader description of the x- and y-intercepts of the Logarithm function in the interactive graph widget.',
  },
  srLogarithmXIntercept: {
    message: 'The x-intercept is at { xIntercept } comma 0.',
    context:
      'Screen reader description of the x-intercept of the Logarithm function in the interactive graph widget, used when the curve has no y-intercept.',
  },
  srLogarithmInteractiveElements: {
    message:
      'Logarithmic graph with points at { point1X } comma { point1Y }, { point2X } comma { point2Y }, and a vertical asymptote at x equals { asymptoteX }.',
    context:
      'Screen reader description of all the elements available to interact with within the Logarithm function in the interactive graph widget.',
  },
  srLogarithmAsymptote: {
    message: 'Vertical asymptote at x equals { asymptoteX }',
    context:
      'Aria label for the draggable vertical asymptote line in the Logarithm function in the interactive graph widget.',
  },
  srAbsoluteValueGraph: {
    message: 'An absolute value on a coordinate plane.',
    context:
      'Aria label for the container containing an Absolute Value function in the interactive graph widget.',
  },
  srAbsoluteValueVertexPoint: {
    message: 'Vertex point at { x } comma { y }.',
    context:
      'Aria label for the Point defining the vertex of the Absolute Value function in the interactive graph widget.',
  },
  srAbsoluteValueVertexPointWithLabel: {
    message: 'Vertex point { pointLabel } at { x } comma { y }.',
    context:
      "Aria label for the Point defining the vertex of the Absolute Value function in the interactive graph widget. { pointLabel } is an author-provided custom label for the point (e.g. 'A').",
  },
  srAbsoluteValueArmPoint: {
    message: 'Point on arm at { x } comma { y }.',
    context:
      'Aria label for the second Point defining the slope of the Absolute Value function in the interactive graph widget.',
  },
  srAbsoluteValueArmPointWithLabel: {
    message: 'Point { pointLabel } on arm at { x } comma { y }.',
    context:
      "Aria label for the second Point defining the slope of the Absolute Value function in the interactive graph widget. { pointLabel } is an author-provided custom label for the point (e.g. 'A').",
  },
  srAbsoluteValueSlope: {
    message: 'The slope is { slope }.',
    context:
      'Screen reader description of the slope of the arms of the Absolute Value function in the interactive graph widget. Read alongside the point on the arm.',
  },
  srAbsoluteValueOpensUp: {
    message: 'The graph opens upward.',
    context:
      'Screen reader description noting that the Absolute Value graph opens upward (positive slope).',
  },
  srAbsoluteValueOpensDown: {
    message: 'The graph opens downward.',
    context:
      'Screen reader description noting that the Absolute Value graph opens downward (negative slope).',
  },
  srAbsoluteValueVertex: {
    message: 'Vertex is at { x } comma { y }.',
    context:
      'Screen reader description of the vertex location of the Absolute Value function in the interactive graph widget.',
  },
  srAbsoluteValueVertexOrigin: {
    message: 'Vertex is at the origin.',
    context:
      'Screen reader description of the vertex of the Absolute Value function when it sits exactly at the origin (0, 0).',
  },
  srAbsoluteValueTwoXIntercepts: {
    message: 'The X-intercepts are at { intercept1 } comma 0 and { intercept2 } comma 0.',
    context:
      'Screen reader description of the two x-intercepts of the Absolute Value function in the interactive graph widget.',
  },
  srAbsoluteValueOneXIntercept: {
    message: 'The X-intercept is at { intercept } comma 0.',
    context:
      'Screen reader description of the single x-intercept of the Absolute Value function in the interactive graph widget, used when the vertex sits on the x-axis.',
  },
  srAbsoluteValueYIntercept: {
    message: 'The Y-intercept is at 0 comma { intercept }.',
    context:
      'Screen reader description of the y-intercept of the Absolute Value function in the interactive graph widget.',
  },
  srAbsoluteValueInteractiveElements: {
    message:
      'Absolute value graph with vertex point at { point1X } comma { point1Y }, arm point at { point2X } comma { point2Y } and slope of { slope }.',
    context:
      'Screen reader description of all the elements available to interact with within the Absolute Value function in the interactive graph widget.',
  },
  srTangentGraph: {
    message: 'A tangent curve on a coordinate plane.',
    context:
      'Aria label for the container containing a Tangent function in the interactive graph widget.',
  },
  srTangentInflectionPoint: {
    message: 'Inflection point at { x } comma { y }.',
    context:
      'Aria label for the Point defining the inflection point of the Tangent function in the interactive graph widget.',
  },
  srTangentInflectionPointWithLabel: {
    message: 'Inflection point { pointLabel } at { x } comma { y }.',
    context:
      "Aria label for the Point defining the inflection point of the Tangent function in the interactive graph widget. { pointLabel } is an author-provided custom label for the point (e.g. 'A').",
  },
  srTangentControlPoint: {
    message: 'Control point at { x } comma { y }.',
    context:
      'Aria label for the second control point of the Tangent function in the interactive graph widget.',
  },
  srTangentControlPointWithLabel: {
    message: 'Control point { pointLabel } at { x } comma { y }.',
    context:
      "Aria label for the second control point of the Tangent function in the interactive graph widget. { pointLabel } is an author-provided custom label for the point (e.g. 'A').",
  },
  srTangentDescriptionPoints: {
    message:
      'The curve passes through an inflection point at { inflectionX } comma { inflectionY } and a control point at { controlX } comma { controlY }.',
    context:
      'Screen reader description of the Tangent function in the interactive graph widget, naming the inflection point and the control point the curve passes through.',
  },
  srTangentIncreasing: {
    message: 'The curve increases through the inflection point, repeating every { period } units.',
    context:
      'Screen reader description of the Tangent function in the interactive graph widget. Variant for a curve that increases through the inflection point. The period is how often the curve repeats, in graph units.',
  },
  srTangentDecreasing: {
    message: 'The curve decreases through the inflection point, repeating every { period } units.',
    context:
      'Screen reader description of the Tangent function in the interactive graph widget. Variant for a curve that decreases through the inflection point. The period is how often the curve repeats, in graph units.',
  },
  srTangentAsymptotes: {
    message:
      'The nearest vertical asymptotes are at x equals { leftAsymptote } and x equals { rightAsymptote }.',
    context:
      'Screen reader description of the two nearest vertical asymptotes of the Tangent function in the interactive graph widget, one on either side of the inflection point.',
  },
  srTangentInteractiveElements: {
    message:
      'Tangent graph with inflection point at { point1X } comma { point1Y } and control point at { point2X } comma { point2Y }.',
    context:
      'Screen reader description of all the elements available to interact with within the Tangent function in the interactive graph widget.',
  },
  imageExploreButton: 'Explore image',
  imageExploreButtonAriaLabel: 'Explore image and description',
  imageAlternativeTitle: 'Explore image and description',
  imageDescriptionLabel: 'Description',
  imageZoomAriaLabel: 'Make image bigger.',
  imageResetZoomAriaLabel: 'Close image.',
  gifPlayButtonLabel: 'Play Animation',
  gifPauseButtonLabel: 'Pause Animation',
  definitionIdentifier: 'Definition of: { word }',
  fingerTap: 'Tap with one or two fingers to open keyboard',
  before: 'before { obj }',
  after: 'after { obj }',
  'beginning of': 'beginning of { obj }',
  'end of': 'end of { obj }',
  Baseline: 'Baseline',
  Superscript: 'Superscript',
  selected: '{ obj } selected',
  'no answer': 'no answer',
  'nothing selected': 'nothing selected',
  'nothing to the right': 'nothing to the right',
  'nothing to the left': 'nothing to the left',
  'block is empty': 'block is empty',
  'nothing above': 'nothing above',
  labelValue: '{ label }: { value }',
  plus: {
    message: 'Plus',
    context: "A label for a 'plus' sign.",
  },
  minus: {
    message: 'Minus',
    context: "A label for a 'minus' sign.",
  },
  negative: {
    message: 'Negative',
    context: "A label for a 'negative' sign.",
  },
  times: {
    message: 'Multiply',
    context: "A label for a 'multiply' sign.",
  },
  divide: {
    message: 'Divide',
    context: "A label for a 'divide' sign.",
  },
  decimal: {
    message: 'Decimal',
    context: "A label for a 'decimal' sign (represented as '.' or ',').",
  },
  percent: {
    message: 'Percent',
    context: "A label for a 'percent' sign (represented as '%').",
  },
  cdot: {
    message: 'Multiply',
    context: "A label for a 'centered dot' multiplication sign (represented as '⋅').",
  },
  equalsSign: {
    message: 'Equals sign',
    context: "A label for an 'equals' sign (represented as '=').",
  },
  notEqualsSign: {
    message: 'Not-equals sign',
    context: "A label for a 'not-equals' sign (represented as '≠').",
  },
  greaterThanSign: {
    message: 'Greater than sign',
    context: "A label for a 'greater than' sign (represented as '>').",
  },
  lessThanSign: {
    message: 'Less than sign',
    context: "A label for a 'less than' sign (represented as '<').",
  },
  greaterThanOrEqualToSign: {
    message: 'Greater than or equal to sign',
    context: "A label for a 'greater than or equal to' sign (represented as '≥').",
  },
  lessThanOrEqualSign: {
    message: 'Less than or equal to sign',
    context: "A label for a 'less than or equal to' sign (represented as '≤').",
  },
  fractionExpressionInNumerator: {
    message: 'Fraction, with current expression in numerator',
    context:
      'A label for a button that creates a new fraction and puts the current expression in the numerator of that fraction.',
  },
  fractionExcludingExpression: {
    message: 'Fraction, excluding the current expression',
    context: 'A label for a button that creates a new fraction next to the cursor.',
  },
  customExponent: {
    message: 'Custom exponent',
    context: 'A label for a button that will allow the user to input a custom exponent.',
  },
  subscript: {
    message: 'Subscript',
    context: 'A label for a button that will allow the user to input a subscript.',
  },
  square: {
    message: 'Square',
    context: 'A label for a button that will square (take to the second power) some math.',
  },
  cube: {
    message: 'Cube',
    context: 'A label for a button that will cube (take to the third power) some math.',
  },
  squareRoot: {
    message: 'Square root',
    context: 'A label for a button that will allow the user to input a square root.',
  },
  cubeRoot: {
    message: 'Cube root',
    context: 'A label for a button that will allow the user to input a cube root.',
  },
  radicalWithCustomRoot: {
    message: 'Radical with custom root',
    context: 'A label for a button that will allow the user to input a radical with a custom root.',
  },
  leftParenthesis: {
    message: 'Left parenthesis',
    context: "A label for a button that will allow the user to input a left parenthesis (i.e. '(')",
  },
  rightParenthesis: {
    message: 'Right parenthesis',
    context:
      "A label for a button that will allow the user to input a right parenthesis (i.e. ')')",
  },
  naturalLog: {
    message: 'Natural logarithm',
    context: 'A label for a button that will allow the user to input a natural logarithm.',
  },
  logBase10: {
    message: 'Logarithm with base 10',
    context: 'A label for a button that will allow the user to input a logarithm with base 10.',
  },
  logCustomBase: {
    message: 'Logarithm with custom base',
    context:
      'A label for a button that will allow the user to input a logarithm with a custom base.',
  },
  sine: {
    message: 'Sine',
    context: 'A label for a button that will allow the user to input a sine function.',
  },
  cosine: {
    message: 'Cosine',
    context: 'A label for a button that will allow the user to input a cosine function.',
  },
  tangent: {
    message: 'Tangent',
    context: 'A label for a button that will allow the user to input a tangent function.',
  },
  pi: {
    message: 'Pi',
    context:
      'A label for a button that will allow the user to input the mathematical constant pi (i.e., π)',
  },
  theta: {
    message: 'Theta',
    context:
      'A label for a button that will allow the user to input the mathematical constant theta (i.e., θ)',
  },
  upArrow: 'Up arrow',
  downArrow: 'Down arrow',
  leftArrow: 'Left arrow',
  navOutOfParentheses: 'Navigate right out of a set of parentheses',
  navOutOfExponent: 'Navigate right out of an exponent',
  navOutOfBase: 'Navigate right out of a base',
  navIntoNumerator: 'Navigate right into the numerator of a fraction',
  navOutOfNumeratorIntoDenominator: 'Navigate right out of the numerator and into the denominator',
  navOutOfDenominator: 'Navigate right out of the denominator of a fraction',
  navOutOfSquareRoot: 'Navigate right out of a square root',
  navOutOfRadicalIndexIntoRadicand:
    'Navigate right out of the index and into the radicand of a radical',
  navOutOfRadical: 'Navigate right out of a radical',
  delete: 'Delete',
  dismiss: {
    message: 'Dismiss',
    context: 'A label for a button that will dismiss/hide a keypad.',
  },
});
