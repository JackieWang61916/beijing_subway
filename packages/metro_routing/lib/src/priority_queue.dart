class PriorityQueue<T> {
  PriorityQueue(this._compare);

  final int Function(T, T) _compare;
  final List<T> _items = [];

  bool get isNotEmpty => _items.isNotEmpty;

  void add(T entry) {
    _items.add(entry);
    var child = _items.length - 1;
    while (child > 0) {
      final parent = (child - 1) ~/ 2;
      if (_compare(_items[parent], _items[child]) <= 0) break;
      _swap(parent, child);
      child = parent;
    }
  }

  T removeFirst() {
    if (_items.isEmpty) {
      throw StateError('Priority queue is empty');
    }
    final first = _items.first;
    final last = _items.removeLast();
    if (_items.isNotEmpty) {
      _items[0] = last;
      var parent = 0;
      while (true) {
        final left = parent * 2 + 1;
        final right = left + 1;
        var smallest = parent;
        if (left < _items.length &&
            _compare(_items[left], _items[smallest]) < 0) {
          smallest = left;
        }
        if (right < _items.length &&
            _compare(_items[right], _items[smallest]) < 0) {
          smallest = right;
        }
        if (smallest == parent) break;
        _swap(parent, smallest);
        parent = smallest;
      }
    }
    return first;
  }

  void _swap(int a, int b) {
    final item = _items[a];
    _items[a] = _items[b];
    _items[b] = item;
  }
}
