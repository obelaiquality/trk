"""A plain question finds the log line that answers it. Imports nothing that a version without facts lacks, so an old commit can run it.
Temp folders and invented data only. Run: python3 -m unittest tests.test_search_question"""
import os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests import test_today_lint as T  # noqa: E402  (its Base sets up a temporary board)


class Question(T.Base):
    def test_a_question_in_plain_words_finds_the_answer(self):
        self.ok('add', 'ws', 'Checkout page')
        self.ok('event', '1', 'The pay button became green.')
        self.assertIn('green', self.ok('search', 'green button'))
        self.assertIn('green', self.ok('search', 'which colour did we choose for the button'))


if __name__ == '__main__':
    unittest.main()
