
import javax.swing.*;
import java.awt.*;
import java.util.Random;

public class WordleAccesibil extends JFrame {

    private final String[] words = {
            "APPLE", "HOUSE", "TRAIN", "BREAD",
            "CHAIR", "PLANT", "WATER", "MOUSE"
    };

    private String secretWord;
    private int attempts = 0;
    private final int MAX_ATTEMPTS = 6;

    private JTextField inputField;
    private JTextArea historyArea;
    private JTextArea statusArea;
    private JLabel attemptsLabel;
    private JButton checkButton;
    private JButton newGameButton;

    public WordleAccesibil() {
        setTitle("Accessible Wordle");
        setSize(650, 550);
        setDefaultCloseOperation(JFrame.EXIT_ON_CLOSE);
        setLocationRelativeTo(null);

        createInterface();
        startNewGame();

        setVisible(true);
        SwingUtilities.invokeLater(() -> inputField.requestFocusInWindow());
    }

    private void createInterface() {
        JPanel mainPanel = new JPanel(new BorderLayout(10, 10));
        mainPanel.setBorder(BorderFactory.createEmptyBorder(20, 20, 20, 20));

        JLabel titleLabel = new JLabel("ACCESSIBLE WORDLE", SwingConstants.CENTER);
        titleLabel.setFont(new Font("Arial", Font.BOLD, 24));

        JLabel instructions = new JLabel(
                "<html><center>Guess the five-letter English word.<br>" +
                        "You have six attempts. Press Enter to submit.</center></html>",
                SwingConstants.CENTER
        );

        attemptsLabel = new JLabel("Attempts remaining: 6", SwingConstants.CENTER);

        JPanel topPanel = new JPanel(new GridLayout(3, 1, 5, 5));
        topPanel.add(titleLabel);
        topPanel.add(instructions);
        topPanel.add(attemptsLabel);

        mainPanel.add(topPanel, BorderLayout.NORTH);

        historyArea = new JTextArea();
        historyArea.setEditable(false);
        historyArea.setFont(new Font("Monospaced", Font.PLAIN, 15));
        historyArea.setLineWrap(true);
        historyArea.setWrapStyleWord(true);

        historyArea.getAccessibleContext().setAccessibleName("Guess history");
        historyArea.getAccessibleContext().setAccessibleDescription(
                "Previous guesses and feedback about each letter."
        );

        JScrollPane scrollPane = new JScrollPane(historyArea);
        scrollPane.setBorder(BorderFactory.createTitledBorder("Guess History"));

        mainPanel.add(scrollPane, BorderLayout.CENTER);

        inputField = new JTextField(10);
        inputField.setFont(new Font("Arial", Font.BOLD, 20));
        inputField.setHorizontalAlignment(JTextField.CENTER);

        inputField.getAccessibleContext().setAccessibleName("Word input");
        inputField.getAccessibleContext().setAccessibleDescription(
                "Enter a five-letter English word and press Enter."
        );

        checkButton = new JButton("Check Word");
        checkButton.setMnemonic('C');

        checkButton.getAccessibleContext().setAccessibleName("Check Word");
        checkButton.getAccessibleContext().setAccessibleDescription(
                "Submit your guess and receive feedback."
        );

        newGameButton = new JButton("New Game");
        newGameButton.setMnemonic('N');

        newGameButton.getAccessibleContext().setAccessibleName("New Game");
        newGameButton.getAccessibleContext().setAccessibleDescription(
                "Start a new game with a different word."
        );

        JPanel inputPanel = new JPanel();
        inputPanel.add(new JLabel("Your guess:"));
        inputPanel.add(inputField);
        inputPanel.add(checkButton);
        inputPanel.add(newGameButton);

        statusArea = new JTextArea(3, 40);
        statusArea.setEditable(false);
        statusArea.setLineWrap(true);
        statusArea.setWrapStyleWord(true);
        statusArea.setFont(new Font("Arial", Font.PLAIN, 15));
        statusArea.setBackground(new Color(240, 240, 240));

        statusArea.getAccessibleContext().setAccessibleName("Game feedback");
        statusArea.getAccessibleContext().setAccessibleDescription(
                "The latest game result. Use Tab to read the feedback."
        );

        JPanel bottomPanel = new JPanel(new BorderLayout(5, 5));
        bottomPanel.add(inputPanel, BorderLayout.NORTH);
        bottomPanel.add(new JScrollPane(statusArea), BorderLayout.CENTER);

        mainPanel.add(bottomPanel, BorderLayout.SOUTH);
        add(mainPanel);

        checkButton.addActionListener(e -> checkGuess());
        inputField.addActionListener(e -> checkGuess());
        newGameButton.addActionListener(e -> startNewGame());
    }

    private void startNewGame() {
        if (secretWord == null) {
            secretWord = "APPLE";
        } else {
            String previousWord = secretWord;
            do {
                secretWord = words[new Random().nextInt(words.length)];
            } while (secretWord.equals(previousWord));
        }

        attempts = 0;

        historyArea.setText("");
        statusArea.setText("New game started. Enter a five-letter word.");
        attemptsLabel.setText("Attempts remaining: 6");

        inputField.setText("");
        inputField.setEnabled(true);
        checkButton.setEnabled(true);

        inputField.requestFocusInWindow();
    }

    private void checkGuess() {
        String guess = inputField.getText().trim().toUpperCase();

        if (guess.length() != 5 || !guess.matches("[A-Z]{5}")) {
            statusArea.setText(
                    "Invalid input. Please enter exactly five English letters."
            );
            statusArea.requestFocusInWindow();
            return;
        }

        attempts++;

        String feedback = evaluateGuess(guess);

        historyArea.append(
                "Attempt " + attempts + ": " + guess + "\n" +
                        feedback + "\n\n"
        );

        attemptsLabel.setText(
                "Attempts remaining: " + (MAX_ATTEMPTS - attempts)
        );

        inputField.setText("");

        if (guess.equals(secretWord)) {
            statusArea.setText(
                    "Congratulations! You guessed the word " +
                            secretWord + " in " + attempts + " attempts."
            );
            endGame();
        } else if (attempts >= MAX_ATTEMPTS) {
            statusArea.setText(
                    "Game over! The correct word was " + secretWord + "."
            );
            endGame();
        } else {
            statusArea.setText(
                    "Your guess was " + guess + ". " +
                            feedback +
                            " Attempts remaining: " +
                            (MAX_ATTEMPTS - attempts)
            );
        }

        // Move focus to the feedback for screen reader users.
        statusArea.setCaretPosition(0);
        statusArea.requestFocusInWindow();
    }

    private String evaluateGuess(String guess) {
        StringBuilder result = new StringBuilder();
        int[] remaining = new int[26];
        boolean[] correct = new boolean[5];

        for (int i = 0; i < 5; i++) {
            if (guess.charAt(i) == secretWord.charAt(i)) {
                correct[i] = true;
            } else {
                remaining[secretWord.charAt(i) - 'A']++;
            }
        }

        for (int i = 0; i < 5; i++) {
            char letter = guess.charAt(i);
            String message;

            if (correct[i]) {
                message = "Correct position";
            } else if (remaining[letter - 'A'] > 0) {
                message = "In the word, but in a different position";
                remaining[letter - 'A']--;
            } else {
                message = "Not in the word";
            }

            result.append("Letter ")
                    .append(i + 1)
                    .append(", ")
                    .append(letter)
                    .append(": ")
                    .append(message)
                    .append(". ");
        }

        return result.toString();
    }

    private void endGame() {
        inputField.setEnabled(false);
        checkButton.setEnabled(false);
    }

    public static void main(String[] args) {
        SwingUtilities.invokeLater(WordleAccesibil::new);
    }
}
