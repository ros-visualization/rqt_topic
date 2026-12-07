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

from rqt_topic.models.topic import TopicModel
from rqt_topic.workers.topic import TopicWorker

from test_msgs.msg import Arrays, BasicTypes, BoundedSequences, UnboundedSequences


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
def make_worker():
    workers = []

    def _make_worker(message_type):
        worker = TopicWorker(
            window_id=0,
            topic=TopicModel(name='/test_topic', message_type=message_type),
        )
        workers.append(worker)
        return worker

    yield _make_worker
    for worker in workers:
        worker.executor.shutdown()
        worker.node.destroy_node()


def basic_types(value):
    return BasicTypes(int32_value=value, float64_value=value / 2)


@pytest.mark.parametrize(
    'type_str, expected',
    [
        ('int32', ('int32', None)),
        ('test_msgs/BasicTypes', ('test_msgs/BasicTypes', None)),
        ('int32[3]', ('int32', 3)),
        ('test_msgs/BasicTypes[3]', ('test_msgs/BasicTypes', 3)),
        ('sequence<int32>', ('int32', '0')),
        ('sequence<test_msgs/BasicTypes>', ('test_msgs/BasicTypes', '0')),
        ('sequence<test_msgs/BasicTypes, 3>', ('test_msgs/BasicTypes', '3')),
    ],
)
def test_extract_array_info(make_worker, type_str, expected):
    worker = make_worker('test_msgs/msg/BasicTypes')
    assert worker.extract_array_info(type_str) == expected


def test_parse_basic_types(make_worker):
    worker = make_worker('test_msgs/msg/BasicTypes')
    content = worker.recursively_parse_message(basic_types(7))
    assert content['int32_value'] == 7
    assert content['float64_value'] == 3.5


def test_parse_fixed_array_of_messages(make_worker):
    worker = make_worker('test_msgs/msg/Arrays')
    msg = Arrays(basic_types_values=[basic_types(i) for i in (1, 2, 3)])
    content = worker.recursively_parse_message(msg)

    # Primitive arrays only show their type
    assert content['int32_values'] == 'int32[3]'
    # Arrays of messages show the received data, not default values
    assert [v['int32_value'] for v in content['basic_types_values'].values()] == [1, 2, 3]
    assert content['basic_types_values'][2]['float64_value'] == 1.5


def test_parse_unbounded_sequence_of_messages(make_worker):
    worker = make_worker('test_msgs/msg/UnboundedSequences')
    msg = UnboundedSequences(basic_types_values=[basic_types(i) for i in range(5)])
    content = worker.recursively_parse_message(msg)

    assert content['int32_values'] == 'sequence<int32>'
    assert len(content['basic_types_values']) == 5
    assert content['basic_types_values'][4]['int32_value'] == 4
    # Empty sequences stay empty
    assert content['constants_values'] == {}


def test_parse_bounded_sequence_of_messages(make_worker):
    worker = make_worker('test_msgs/msg/BoundedSequences')
    msg = BoundedSequences(basic_types_values=[basic_types(9), basic_types(8)])
    content = worker.recursively_parse_message(msg)

    assert content['int32_values'] == 'sequence<int32, 3>'
    assert [v['int32_value'] for v in content['basic_types_values'].values()] == [9, 8]
