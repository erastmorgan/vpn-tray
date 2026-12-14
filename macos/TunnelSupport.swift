// SPDX-FileCopyrightText: 2026 erastmorgan
// SPDX-License-Identifier: MIT
import CoreFoundation
import Darwin
import Foundation
import SystemConfiguration

private enum InvalidConfiguration: Error {
    case unsupported
}

private func integer(_ value: Any?, in range: ClosedRange<Int>) -> Bool {
    guard let number = value as? NSNumber,
          CFGetTypeID(number) != CFBooleanGetTypeID()
    else { return false }
    return range.contains(number.intValue) && Double(number.intValue) == number.doubleValue
}

private func matches(_ value: Any?, _ pattern: String) -> Bool {
    guard let text = value as? String else { return false }
    return text.range(of: pattern, options: .regularExpression) != nil
}

private func isIPAddress(_ value: Any?) -> Bool {
    guard let address = value as? String else { return false }
    var ipv4 = in_addr()
    var ipv6 = in6_addr()
    return inet_pton(AF_INET, address, &ipv4) == 1 || inet_pton(AF_INET6, address, &ipv6) == 1
}

private func configuration(from url: String) throws -> Data {
    let descriptor = open(url, O_RDONLY | O_NOFOLLOW | O_NONBLOCK)
    guard descriptor >= 0 else { throw InvalidConfiguration.unsupported }
    let file = FileHandle(fileDescriptor: descriptor, closeOnDealloc: true)
    var info = stat()
    guard fstat(descriptor, &info) == 0,
          (info.st_mode & S_IFMT) == S_IFREG,
          info.st_size > 0, info.st_size <= 16_384,
          let input = try file.read(upToCount: 16_385), input.count <= 16_384,
          let outbound = try JSONSerialization.jsonObject(with: input) as? [String: Any],
          Set(outbound.keys) == Set(["protocol", "settings", "streamSettings"]),
          outbound["protocol"] as? String == "vless",
          let settings = outbound["settings"] as? [String: Any],
          Set(settings.keys) == Set(["address", "port", "id", "encryption"]),
          isIPAddress(settings["address"]),
          integer(settings["port"], in: 1...65_535),
          let identifier = settings["id"] as? String, (1...36).contains(identifier.utf8.count),
          matches(settings["encryption"], #"\Amlkem768x25519plus\.(native|xorpub|random)\.[01]rtt\.[a-zA-Z0-9_.-]{1,8000}\z"#),
          let stream = outbound["streamSettings"] as? [String: Any],
          Set(stream.keys) == Set(["network", "kcpSettings"]),
          stream["network"] as? String == "kcp",
          let kcp = stream["kcpSettings"] as? [String: Any],
          Set(kcp.keys).isSubset(of: ["mtu", "tti", "uplinkCapacity", "downlinkCapacity",
                                     "cwndMultiplier", "maxSendingWindow"]),
          kcp.values.allSatisfy({ integer($0, in: 0...65_535) })
    else { throw InvalidConfiguration.unsupported }

    return try JSONSerialization.data(withJSONObject: [
        "log": ["loglevel": "warning"],
        "inbounds": [["protocol": "tun", "settings": [
            "name": "utun89", "mtu": 1400, "gateway": ["198.18.47.1/30"],
            "autoSystemRoutingTable": ["0.0.0.0/0", "::/0"], "autoOutboundsInterface": "auto",
        ]]],
        "outbounds": [outbound],
    ])
}

private func publishDNS(parent: pid_t) -> Bool {
    guard let store = SCDynamicStoreCreate(nil, "Erast VPN" as CFString, nil, nil) else {
        return false
    }
    let key = "State:/Network/Service/\(UUID().uuidString)/DNS"
    let dns: [String: Any] = [
        kSCPropNetDNSServerAddresses as String: ["1.1.1.1", "1.0.0.1"],
        kSCPropNetDNSSupplementalMatchDomains as String: [""],
        kSCPropNetDNSSupplementalMatchOrders as String: [1],
        kSCPropInterfaceName as String: "utun89",
    ]
    guard SCDynamicStoreAddTemporaryValue(store, key as CFString, dns as CFDictionary) else {
        return false
    }
    let ready = URL(fileURLWithPath: "/var/run/erast-vpn-dns-ready")
    do {
        try String(parent).write(to: ready, atomically: true, encoding: .utf8)
    } catch {
        return false
    }
    withExtendedLifetime(store) {
        while getppid() == parent { sleep(1) }
    }
    return true
}

do {
    let args = CommandLine.arguments
    guard args.count == 3 else { throw InvalidConfiguration.unsupported }
    switch args[1] {
    case "validate":
        FileHandle.standardOutput.write(try configuration(from: args[2]))
    case "dns":
        guard let parent = pid_t(args[2]), parent > 1, publishDNS(parent: parent) else {
            throw InvalidConfiguration.unsupported
        }
    default:
        throw InvalidConfiguration.unsupported
    }
} catch {
    exit(1)
}
