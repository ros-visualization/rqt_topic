# Copyright 2026 Open Source Robotics Foundation, Inc.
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


import pytest

import rclpy

from rqt_topic.models.topic_list import Checked, CheckStateRole, TopicListModel, Unchecked

BASIC_TYPES = 'test_msgs/msg/BasicTypes'
ARRAYS = 'test_msgs/msg/Arrays'


@pytest.fixture(scope='module', autouse=True)
def ros_context():
    # Other test modules may have already initialized rclpy
    initialized_here = not rclpy.ok()
    if initialized_here:
        rclpy.init()
    yield
    if initialized_here:
        rclpy.shutdown()


@pytest.fixture
def topic_list():
    model = TopicListModel()
    model.set_available_topics([('/a', [BASIC_TYPES]), ('/b', [BASIC_TYPES])])
    yield model
    model.shutdown()


def set_monitor(model, name, monitor):
    row = [t.name for t in model.topics].index(name)
    model.setData(model.index(row, 0), Checked if monitor else Unchecked, CheckStateRole)


def topic(model, name):
    return next(t for t in model.topics if t.name == name)


def test_set_available_topics(topic_list):
    assert [(t.name, t.message_type) for t in topic_list.topics] == [
        ('/a', BASIC_TYPES), ('/b', BASIC_TYPES)
    ]


def test_new_topic_keeps_monitored_topics(topic_list):
    set_monitor(topic_list, '/a', True)
    worker = topic_list.workers['/a']
    monitored_topic = topic(topic_list, '/a')

    # A new topic appears in the graph
    topic_list.set_available_topics(
        [('/a', [BASIC_TYPES]), ('/b', [BASIC_TYPES]), ('/c', [BASIC_TYPES])]
    )

    assert [t.name for t in topic_list.topics] == ['/a', '/b', '/c']
    assert topic(topic_list, '/a') is monitored_topic
    assert topic(topic_list, '/a').monitor
    assert topic_list.workers['/a'] is worker


def test_monitor_twice_does_not_resubscribe(topic_list):
    set_monitor(topic_list, '/a', True)
    worker = topic_list.workers['/a']
    subscriptions = len(list(worker.node.subscriptions))

    # Used to raise ParameterAlreadyDeclaredException
    set_monitor(topic_list, '/a', True)

    assert topic_list.workers['/a'] is worker
    assert len(list(worker.node.subscriptions)) == subscriptions


def test_unmonitor_destroys_worker(topic_list):
    set_monitor(topic_list, '/a', True)
    worker = topic_list.workers['/a']
    executor_thread = worker.executor_thread

    set_monitor(topic_list, '/a', False)

    assert '/a' not in topic_list.workers
    assert worker.node is None
    assert not executor_thread.is_alive()

    # Monitoring again creates a new worker
    set_monitor(topic_list, '/a', True)
    assert topic_list.workers['/a'] is not worker


def test_removed_topic_destroys_worker(topic_list):
    set_monitor(topic_list, '/b', True)
    worker = topic_list.workers['/b']

    topic_list.set_available_topics([('/a', [BASIC_TYPES])])

    assert [t.name for t in topic_list.topics] == ['/a']
    assert topic_list.workers == {}
    assert worker.node is None


def test_changed_type_recreates_topic(topic_list):
    set_monitor(topic_list, '/a', True)
    worker = topic_list.workers['/a']

    topic_list.set_available_topics([('/a', [ARRAYS]), ('/b', [BASIC_TYPES])])

    assert topic(topic_list, '/a').message_type == ARRAYS
    assert not topic(topic_list, '/a').monitor
    assert topic_list.workers == {}
    assert worker.node is None


def test_multiple_types_keeps_monitored_topics(topic_list):
    names_and_types = [('/a', [BASIC_TYPES, ARRAYS]), ('/b', [BASIC_TYPES])]
    topic_list.set_available_topics(names_and_types)
    set_monitor(topic_list, '/a', True)
    worker = topic_list.workers['/a']

    # Refreshing with the same multi-type topic must not reset it
    topic_list.set_available_topics(names_and_types)

    assert topic(topic_list, '/a').monitor
    assert topic_list.workers['/a'] is worker


def test_shutdown_destroys_all_workers(topic_list):
    set_monitor(topic_list, '/a', True)
    set_monitor(topic_list, '/b', True)
    workers = list(topic_list.workers.values())

    topic_list.shutdown()

    assert topic_list.workers == {}
    assert all(worker.node is None for worker in workers)
