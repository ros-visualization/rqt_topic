# Copyright 2025 Open Source Robotics Foundation, Inc.
# All rights reserved.
#
# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions
# are met:
#
#   * Redistributions of source code must retain the above copyright
#     notice, this list of conditions and the following disclaimer.
#   * Redistributions in binary form must reproduce the above
#     copyright notice, this list of conditions and the following
#     disclaimer in the documentation and/or other materials provided
#     with the distribution.
#   * Neither the name of the Willow Garage, Inc. nor the names of its
#     contributors may be used to endorse or promote products derived
#     from this software without specific prior written permission.
#
# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS
# "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT
# LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS
# FOR A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE
# COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT,
# INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING,
# BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES;
# LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
# CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT
# LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN
# ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
# POSSIBILITY OF SUCH DAMAGE.

import re

from python_qt_binding.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QObject,
    QSortFilterProxyModel,
    Qt,
    Signal,
    Slot,
)

from rqt_topic.models.message import MessageModel

BackgroundRole = Qt.ItemDataRole.BackgroundRole
DisplayRole = Qt.ItemDataRole.DisplayRole
Horizontal = Qt.Orientation.Horizontal
Vertical = Qt.Orientation.Vertical

DEFAULT_QUEUE_SIZE = 100
QUEUE_SIZE_LIMIT = 1_000_000


def parse_queue_size(text: str) -> int:
    """Convert user input into a queue size between 1 and QUEUE_SIZE_LIMIT."""
    try:
        queue_size = int(text)
    except (TypeError, ValueError):
        return 1
    return max(1, min(QUEUE_SIZE_LIMIT, queue_size))


def compile_query(query: str) -> re.Pattern:
    """Compile a search query as a regex, or as a literal if it is not a valid regex."""
    try:
        return re.compile(query)
    except re.error:
        return re.compile(re.escape(query))


class MessageListSignals(QObject):
    updateQueueSize = Signal(int)
    addMessage = Signal(MessageModel)


class MessageListModel(QAbstractTableModel):

    def __init__(self, *args, messages=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.messages = messages or []
        self.columns = list(MessageModel.model_fields.keys())
        self.highlight_new_messages = True
        self.queue_size = DEFAULT_QUEUE_SIZE

        self.signals = MessageListSignals()

        self.signals.updateQueueSize.connect(self.update_queue)
        self.signals.addMessage.connect(self.add_new_message)

    def data(self, index, role):
        """
        Call for every cell in the table.

        Returns different things depending on the given role.
        """
        # TODO(evan.flynn): extend this to handle formatting / colors for specific
        # data:
        # https://www.pythonguis.com/tutorials/pyside-qtableview-modelviews-numpy-pandas/

        assert self.checkIndex(index)
        row, column = index.row(), self.columns[index.column()]
        msg = self.messages[row]
        if role == DisplayRole:
            value = getattr(msg, column, None)
            if not value or not msg.topic or not msg.message_type:
                return ''
            if column == 'timestamp':
                return msg.timestamp.isoformat()
            return str(value)
        # Use this role to set the background color of cells
        elif role == BackgroundRole:
            return msg.color_from_timestamp() if self.highlight_new_messages else None

    def columnCount(self, parent: QModelIndex = QModelIndex()):
        if parent.isValid():
            return 0
        return len(self.columns)

    def rowCount(self, parent: QModelIndex = QModelIndex()):
        if parent.isValid() and parent.column() != 0:
            return 0
        return len(self.messages)

    def headerData(self, index, orientation, role):
        if role == DisplayRole:
            if orientation == Horizontal:
                return self.columns[index]
            elif orientation == Vertical:
                return index + 1  # starts at 0, so +1
        return None

    @Slot(int)
    def update_queue(self, queue_size: int = DEFAULT_QUEUE_SIZE):
        """Fill the message list with dummy data up to the new input queue limit."""
        # Update queue size with new value, the queue always holds at least one message
        self.queue_size = max(1, min(QUEUE_SIZE_LIMIT, int(queue_size)))
        # In case queue size was decreased
        while len(self.messages) > self.queue_size:
            self.messages.pop(0)
        while len(self.messages) < self.queue_size:
            self.messages.append(MessageModel())
        # rows were added, so emit a layoutChanged signal
        self.layoutChanged.emit()

    def update_row(self, row: int):
        if row == -1:
            row = len(self.messages) - 1
        self.dataChanged.emit(
            self.index(row, 0), self.index(row, len(self.columns) - 1)
        )

    @Slot(MessageModel)
    def add_new_message(self, msg: MessageModel):
        # Add msg to end of list
        self.messages.append(msg)
        if len(self.messages) > self.queue_size:
            self.messages.pop(0)
        # Update the last row
        self.update_row(-1)

    def clear(self):
        for row, msg in enumerate(self.messages):
            msg.clear()
            self.update_row(row)


class MessageListProxySignals(QObject):
    searchForStr = Signal(str)


class MessageListProxy(QSortFilterProxyModel):
    """A proxy model to enable sort and filtering of the underlying MessageListModel."""

    def __init__(self, model: MessageListModel, parent=None):
        super().__init__(parent)
        self.model = model
        self.setSourceModel(self.model)

        self.signals = MessageListProxySignals()

        self.signals.searchForStr.connect(self.update_search_filter)

        self.query_string = ''
        self.queryRE = re.compile(r'.*')

    @Slot(str)
    def update_search_filter(self, search_query: str):
        self.query_string = search_query
        # for now use the same regex for all columns, could be enhanced down the road
        self.queryRE = compile_query(search_query)
        self.invalidateFilter()

    def matches_query(self, value: str) -> bool:
        return self.queryRE.match(value) is not None or self.query_string in value

    def filterAcceptsRow(self, sourceRow: int, sourceParent: QModelIndex) -> bool:
        """Return true if row should be displayed, false otherwise."""
        model = self.sourceModel()
        message = model.messages[sourceRow]

        # Don't display the row if the topic or message type are not known
        if not message.topic or not message.message_type:
            return False

        if self.query_string or self.queryRE:
            if any(
                self.matches_query(
                    str(model.index(sourceRow, column, sourceParent).data())
                )
                for column in range(len(model.columns))
            ):
                return True
        return False
