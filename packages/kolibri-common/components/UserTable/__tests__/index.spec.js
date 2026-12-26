
import { render, screen, fireEvent } from '@testing-library/vue';
import { UserKinds } from 'kolibri/constants';
import UserTable from '../index';

const TEST_USERS = [
  {
    id: 'id-learner',
    full_name: 'Learner Full Name',
    kind: UserKinds.LEARNER,
    username: 'username-learner',
  },
  {
    id: 'id-coach',
    full_name: 'Coach Full Name',
    kind: UserKinds.COACH,
    username: 'username-coach',
  },
];

const renderUserTable = (props = {}) =>
  render(UserTable, {
    props: {
      users: TEST_USERS,
      value: [],
      ...props,
    },
  });

const getInput = testId => screen.getByTestId(testId).querySelector('input');

describe('UserTable', () => {
  describe('Rendering', () => {
    it('renders the user table', () => {
      renderUserTable();

      expect(screen.getByTestId('fullNameHeader')).toBeInTheDocument();
      expect(screen.getByTestId('usernameHeader')).toBeInTheDocument();
    });

    it('displays the Full name and Username headers', () => {
      renderUserTable();

      expect(screen.getByTestId('fullNameHeader')).toHaveTextContent('Full name');
      expect(screen.getByTestId('usernameHeader')).toHaveTextContent('Username');
      expect(screen.getByTestId('fullNameHeader')).not.toHaveClass('visuallyhidden');
      expect(screen.getByTestId('usernameHeader')).not.toHaveClass('visuallyhidden');
    });

    it('provides a visually hidden Role header', () => {
      renderUserTable();

      expect(screen.getByTestId('roleHeader')).toHaveTextContent('Role');
      expect(screen.getByTestId('roleHeader')).toHaveClass('visuallyhidden');
    });

    it('displays the empty message when there are no users', () => {
      renderUserTable({
        users: [],
        emptyMessage: 'There are no users',
      });

      expect(screen.getByText('There are no users')).toBeInTheDocument();
    });

    it('displays each user full name and username', () => {
      renderUserTable();

      expect(screen.getByText('Learner Full Name')).toBeInTheDocument();
      expect(screen.getByText('Coach Full Name')).toBeInTheDocument();
      expect(screen.getByText('username-learner')).toBeInTheDocument();
      expect(screen.getByText('username-coach')).toBeInTheDocument();
    });

    it('does not display selection controls when selection is disabled', () => {
      renderUserTable();

      expect(screen.queryByTestId('selectAllCheckbox')).not.toBeInTheDocument();
      expect(screen.queryByTestId('userCheckbox')).not.toBeInTheDocument();
      expect(screen.queryByTestId('userRadioButton')).not.toBeInTheDocument();
    });

    it('displays a role badge only for non-learner users', () => {
      renderUserTable();

      expect(screen.getAllByTestId('userRoleBadge')).toHaveLength(1);
      expect(screen.getByTestId('userRoleBadge')).toHaveTextContent('Facility coach');
    });

    it('provides visually hidden role labels for users', () => {
      renderUserTable();

      const roleLabels = screen.getAllByTestId('userRoleLabel');

      expect(roleLabels).toHaveLength(2);
      expect(roleLabels[0]).toHaveTextContent('Learner');
      expect(roleLabels[1]).toHaveTextContent('Facility coach');

      roleLabels.forEach(label => {
        expect(label).toHaveClass('visuallyhidden');
      });
    });
  });

  describe('Multiple selection', () => {
    it('displays a select-all checkbox', () => {
      renderUserTable({
        selectable: true,
        enableMultipleSelection: true,
      });

      expect(screen.getByTestId('selectAllCheckbox')).toBeInTheDocument();
    });

    it('disables the select-all checkbox when there are no users', () => {
      renderUserTable({
        users: [],
        selectable: true,
        enableMultipleSelection: true,
      });

      expect(getInput('selectAllCheckbox')).toBeDisabled();
    });

    it('disables the select-all checkbox when the table is disabled', () => {
      renderUserTable({
        selectable: true,
        enableMultipleSelection: true,
        disabled: true,
      });

      expect(getInput('selectAllCheckbox')).toBeDisabled();
    });

    it('enables the select-all checkbox when users are available', () => {
      renderUserTable({
        selectable: true,
        enableMultipleSelection: true,
      });

      expect(getInput('selectAllCheckbox')).toBeEnabled();
    });

    it('selects all users when the select-all checkbox is checked', async () => {
      const { emitted } = renderUserTable({
        selectable: true,
        enableMultipleSelection: true,
      });

      await fireEvent.click(getInput('selectAllCheckbox'));

      expect(emitted().input[0][0]).toEqual(['id-learner', 'id-coach']);
    });

    it('preserves previously selected users when selecting all', async () => {
      const { emitted } = renderUserTable({
        selectable: true,
        enableMultipleSelection: true,
        value: ['another-user'],
      });

      await fireEvent.click(getInput('selectAllCheckbox'));

      expect(emitted().input[0][0]).toEqual([
        'another-user',
        'id-learner',
        'id-coach',
      ]);
    });

    it('removes all visible users when the select-all checkbox is unchecked', async () => {
      const { emitted } = renderUserTable({
        selectable: true,
        enableMultipleSelection: true,
        value: ['id-learner', 'id-coach'],
      });

      await fireEvent.click(getInput('selectAllCheckbox'));

      expect(emitted().input[0][0]).toEqual([]);
    });

    it('preserves previously selected users when unchecking all', async () => {
      const { emitted } = renderUserTable({
        selectable: true,
        enableMultipleSelection: true,
        value: ['another-user', 'id-learner', 'id-coach'],
      });

      await fireEvent.click(getInput('selectAllCheckbox'));

      expect(emitted().input[0][0]).toEqual(['another-user']);
    });

    it('displays a checkbox for each user', () => {
      renderUserTable({
        selectable: true,
        enableMultipleSelection: true,
      });

      expect(screen.getAllByTestId('userCheckbox')).toHaveLength(2);
    });

    it('disables user checkboxes when the table is disabled', () => {
      renderUserTable({
        selectable: true,
        enableMultipleSelection: true,
        disabled: true,
      });

      screen.getAllByTestId('userCheckbox').forEach(checkbox => {
        expect(checkbox.querySelector('input')).toBeDisabled();
      });
    });

    it('enables user checkboxes when the table is not disabled', () => {
      renderUserTable({
        selectable: true,
        enableMultipleSelection: true,
      });

      screen.getAllByTestId('userCheckbox').forEach(checkbox => {
        expect(checkbox.querySelector('input')).toBeEnabled();
      });
    });

    it('selects a user when their checkbox is checked', async () => {
      const { emitted } = renderUserTable({
        selectable: true,
        enableMultipleSelection: true,
      });

      const checkboxes = screen.getAllByTestId('userCheckbox');

      await fireEvent.click(checkboxes[0].querySelector('input'));

      expect(emitted().input[0][0]).toEqual(['id-learner']);
    });

    it('preserves other selected users when selecting a user', async () => {
      const { emitted } = renderUserTable({
        selectable: true,
        enableMultipleSelection: true,
        value: ['another-user'],
      });

      const checkboxes = screen.getAllByTestId('userCheckbox');

      await fireEvent.click(checkboxes[0].querySelector('input'));

      expect(emitted().input[0][0]).toEqual(['another-user', 'id-learner']);
    });

    it('removes a user from the selection when their checkbox is unchecked', async () => {
      const { emitted } = renderUserTable({
        selectable: true,
        enableMultipleSelection: true,
        value: ['id-learner', 'id-coach'],
      });

      const checkboxes = screen.getAllByTestId('userCheckbox');

      await fireEvent.click(checkboxes[0].querySelector('input'));

      expect(emitted().input[0][0]).toEqual(['id-coach']);
    });

    it('preserves other selected users when unchecking a user', async () => {
      const { emitted } = renderUserTable({
        selectable: true,
        enableMultipleSelection: true,
        value: ['another-user', 'id-learner'],
      });

      const checkboxes = screen.getAllByTestId('userCheckbox');

      await fireEvent.click(checkboxes[0].querySelector('input'));

      expect(emitted().input[0][0]).toEqual(['another-user']);
    });
  });

  describe('Single selection', () => {
    it('does not display a select-all checkbox', () => {
      renderUserTable({
        selectable: true,
        enableMultipleSelection: false,
      });

      expect(screen.queryByTestId('selectAllCheckbox')).not.toBeInTheDocument();
    });

    it('displays a radio button for each user', () => {
      renderUserTable({
        selectable: true,
        enableMultipleSelection: false,
      });

      expect(screen.getAllByTestId('userRadioButton')).toHaveLength(2);
    });

    it('disables radio buttons when the table is disabled', () => {
      renderUserTable({
        selectable: true,
        enableMultipleSelection: false,
        disabled: true,
      });

      screen.getAllByTestId('userRadioButton').forEach(radioButton => {
        expect(radioButton.querySelector('input')).toBeDisabled();
      });
    });

    it('enables radio buttons when the table is not disabled', () => {
      renderUserTable({
        selectable: true,
        enableMultipleSelection: false,
      });

      screen.getAllByTestId('userRadioButton').forEach(radioButton => {
        expect(radioButton.querySelector('input')).toBeEnabled();
      });
    });

    it('selects a user when their radio button is selected', async () => {
      const { emitted } = renderUserTable({
        selectable: true,
        enableMultipleSelection: false,
      });

      const radioButtons = screen.getAllByTestId('userRadioButton');

      await fireEvent.click(radioButtons[0].querySelector('input'));

      expect(emitted().input[0][0]).toEqual(['id-learner']);
    });
  });
});
