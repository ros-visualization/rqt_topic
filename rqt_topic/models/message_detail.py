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

from __future__ import annotations

import re
from typing import Any, List, Optional

from python_qt_binding.QtCore import (
    QAbstractItemModel,
    QModelIndex,
    QObject,
    QSortFilterProxyModel,
    Qt,
    Signal,
    Slot,
)

DisplayRole = Qt.ItemDataRole.DisplayRole
ItemIsSelectable = Qt.ItemFlag.ItemIsSelectable
ItemIsEnabled = Qt.ItemFlag.ItemIsEnabled
NoItemFlags = Qt.ItemFlag.NoItemFlags


class MessageDetailItem:
    """A single field of a message, plain Python node of the MessageDetailModel tree."""

    def __init__(
        self, name: str, message: Any = None, parent_item: Optional[MessageDetailItem] = None
    ):
        self.name = name
        self.message = message
        self.parent_item = parent_item
        self.children: List[MessageDetailItem] = []
        if isinstance(message, dict):
            self.children = [
                MessageDetailItem(name=str(field), message=value, parent_item=self)
                for field, value in message.items()
            ]

    def row(self) -> int:
        if self.parent_item is None:
            return 0
        return self.parent_item.children.index(self)

    def has_same_structure(self, message: Any) -> bool:
        """Return True if the given message has the same fields as this item."""
        if not isinstance(message, dict):
            return not self.children
        if [child.name for child in self.children] != [str(field) for field in message]:
            return False
        return all(
            child.has_same_structure(value)
            for child, value in zip(self.children, message.values())
        )


class MessageDetailSignals(QObject):
    updateMsg = Signal(object)


class MessageDetailModel(QAbstractItemModel):
    """Tree model of the fields of a message, each nested message is a branch."""

    def __init__(self, name: str = 'message', message: Any = None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.columns = ['Field', 'Content']
        self.root = MessageDetailItem(name=name, message={})

        self.signals = MessageDetailSignals()
        self.signals.updateMsg.connect(self.update)

        if message is not None:
            self.update(message)

    @property
    def name(self) -> str:
        return self.root.name

    @property
    def message(self) -> Any:
        return self.root.message

    @property
    def children(self) -> List[MessageDetailItem]:
        return self.root.children

    @Slot(object)
    def update(self, msg: Any):
        """Show the given message, only updating values if its fields did not change."""
        if not isinstance(msg, dict) or not self.root.has_same_structure(msg):
            self.beginResetModel()
            self.root = MessageDetailItem(
                name=self.root.name, message=msg if isinstance(msg, dict) else {}
            )
            self.endResetModel()
            return
        self.update_values(self.root, msg, QModelIndex())

    # Kept for backwards compatibility
    parse_msg_dict = update

    def update_values(self, item: MessageDetailItem, msg: dict, parent: QModelIndex):
        item.message = msg
        for row, (child, value) in enumerate(zip(item.children, msg.values())):
            child.message = value
            if child.children:
                self.update_values(child, value, self.index(row, 0, parent))
        if item.children:
            self.dataChanged.emit(
                self.index(0, 1, parent), self.index(len(item.children) - 1, 1, parent)
            )

    def clear(self):
        self.beginResetModel()
        self.root = MessageDetailItem(name=self.root.name, message={})
        self.endResetModel()

    def item(self, index: QModelIndex) -> MessageDetailItem:
        return index.internalPointer() if index.isValid() else self.root

    def index(self, row: int, column: int, parent: QModelIndex = QModelIndex()) -> QModelIndex:
        if not self.hasIndex(row, column, parent):
            return QModelIndex()
        return self.createIndex(row, column, self.item(parent).children[row])

    def parent(self, child: QModelIndex = QModelIndex()) -> QModelIndex:
        if not child.isValid():
            return QModelIndex()
        parent_item = child.internalPointer().parent_item
        if parent_item is None or parent_item is self.root:
            return QModelIndex()
        return self.createIndex(parent_item.row(), 0, parent_item)

    def data(self, index: QModelIndex, role: int = DisplayRole):
        if not index.isValid() or role != DisplayRole:
            return None
        item = index.internalPointer()
        if index.column() == 0:
            return str(item.name)
        return str(item.message)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return len(self.columns)

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid() and parent.column() != 0:
            return 0
        return len(self.item(parent).children)

    def headerData(self, section, orientation, role=DisplayRole):
        if role == DisplayRole:
            if section == 0:
                return 'Field'
            elif section == 1:
                return 'Data'
        return None

    def flags(self, index: QModelIndex):
        if not index.isValid():
            return NoItemFlags
        return ItemIsSelectable | ItemIsEnabled


class MessageDetailProxySignals(QObject):
    searchForStr = Signal(str)


class MessageDetailProxy(QSortFilterProxyModel):
    """A proxy model to enable sort and filtering of the underlying MessageDetailModel."""

    def __init__(
        self,
        model: MessageDetailModel,
        *args,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)

        self.setSourceModel(model)

        self.signals = MessageDetailProxySignals()

        self.signals.searchForStr.connect(self.update_search_filter)

        self.query_string = ''
        self.queryRE = re.compile(r'.*')

    @Slot(str)
    def update_search_filter(self, search_query: str):
        self.query_string = search_query
        # for now use the same query for both field and content
        self.queryRE = re.compile(search_query)
        self.invalidateFilter()

    def matches_query(self, value: str) -> bool:
        return self.queryRE.match(value) is not None or self.query_string in value

    def filterAcceptsRow(self, sourceRow: int, sourceParent: QModelIndex) -> bool:
        """Return true if row should be displayed, false otherwise."""
        model = self.sourceModel()

        # Iterate over every column to check for query
        if any(
            # Check if value matches query string (either regex or simple search)
            self.matches_query(
                str(model.index(sourceRow, column, sourceParent).data())
            )
            for column in range(len(model.columns))
        ):
            return True
        return False
