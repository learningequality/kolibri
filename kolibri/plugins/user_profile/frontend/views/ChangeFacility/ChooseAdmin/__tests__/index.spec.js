import { computed } from 'vue';
import { render, screen, fireEvent } from '@testing-library/vue';
import ChooseAdmin from '../index.vue';

const sendMachineEvent = jest.fn();
function renderComponent({ userId, sourceFacilityUsers } = {}) {
  render(ChooseAdmin, {
    provide: {
      changeFacilityService: {
        send: sendMachineEvent,
      },
      state: computed(() => ({
        userId,
        sourceFacilityUsers,
      })),
    },
  });
}

const TEST_CURRENT_USER_ID = 'current-id';
const TEST_FACILITY_USERS = [
  {
    id: TEST_CURRENT_USER_ID,
    full_name: 'Current User',
    username: 'currentuser',
  },
  {
    id: 'learner-1',
    full_name: 'Learner 1',
    username: 'learner1',
  },
  {
    id: 'learner-2',
    full_name: 'Learner 2',
    username: 'learner2',
  },
];

describe(`ChangeFacility/ChooseAdmin`, () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  it(`smoke test`, () => {
    render(ChooseAdmin);
    expect(screen.getByRole('heading', { name: /choose a new super admin/i })).toBeInTheDocument();
  });

  it('shows the title and the description', () => {
    renderComponent();
    expect(screen.getByRole('heading', { name: /choose a new super admin/i })).toBeInTheDocument();
    expect(screen.getByText(/choose someone to manage channels and user accounts/i)).toBeInTheDocument();
  });

  it('shows a selectable table with all facility users except of a current user', () => {
    renderComponent({
      userId: TEST_CURRENT_USER_ID,
      sourceFacilityUsers: TEST_FACILITY_USERS,
    });
    const userTable = screen.getByTestId('userTable');
    expect(userTable).toBeTruthy();
    expect(userTable).not.toHaveTextContent('Current User');
  });

  it(`shows the back button`, () => {
    renderComponent();
    expect(screen.getByRole('button', { name: /back/i })).toBeInTheDocument();
  });

  it(`clicking the back button sends the back event to the state machine`, () => {
    renderComponent();
    fireEvent.click(screen.getByRole('button', { name: /back/i }));
    expect(sendMachineEvent).toHaveBeenCalledWith({
      type: 'BACK',
    });
  });

  it(`shows the continue button`, () => {
    renderComponent();
    expect(screen.getByRole('button', { name: /continue/i })).toBeInTheDocument();
  });

  describe(`when a new super admin is not selected`, () => {
    it(`continue button is disabled`, () => {
      renderComponent();
      expect(screen.getByRole('button', { name: /continue/i })).toBeDisabled();
    });
  });

  describe(`when a new super admin is selected`, () => {
    beforeEach(async () => {
      renderComponent({
        userId: TEST_CURRENT_USER_ID,
        sourceFacilityUsers: TEST_FACILITY_USERS,
      });
      // Click on Learner 2's radio button
      const learner2Radio = screen.getByLabelText(/Learner 2/i);
      await fireEvent.click(learner2Radio);
    });

    it(`continue button is enabled`, () => {
      expect(screen.getByRole('button', { name: /continue/i })).not.toBeDisabled();
    });

    it(`clicking the continue button sends the select new super admin and continue events to the state machine`, () => {
      fireEvent.click(screen.getByRole('button', { name: /continue/i }));
      expect(sendMachineEvent).toHaveBeenCalledWith({
        type: 'SELECTNEWSUPERADMIN',
        value: 'learner-2',
      });
      expect(sendMachineEvent).toHaveBeenCalledWith({
        type: 'CONTINUE',
      });
    });
  });
});